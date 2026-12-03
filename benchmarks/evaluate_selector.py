"""Train on development families and evaluate on the reserved orders."""

import argparse
from collections import Counter
import csv
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Callable

import sklearn
from sklearn.tree import export_text

from src.optimizer import run_strategy

from .jobs import DEFAULT_SEED, GENERATOR_VERSION, Job, suite
from .run import measure
from .selector import CHOICES, FEATURE_NAMES, FIXED_STRATEGY, choose_depth
from .selector import development_examples, order_features, train_tree


BUDGET_SECONDS = 0.25
REPEATS = 3


@dataclass(frozen=True)
class Trial:
    strategy: str
    status: str
    sheets: int
    elapsed_ms: float


def run_policy(job: Job, pick: Callable[[Job], str], budget: float = BUDGET_SECONDS) -> Trial:
    started = perf_counter()
    strategy = pick(job)
    remaining = budget - (perf_counter() - started)
    if remaining <= 0:
        return Trial(strategy, "timeout", 0, (perf_counter() - started) * 1000)
    candidate, expired = run_strategy(job.parts, job.stock, strategy, remaining)
    elapsed = perf_counter() - started
    if candidate.validation.errors:
        status = "invalid"
    elif expired or elapsed > budget:
        status = "timeout"
    else:
        status = "complete" if candidate.validation.complete else "incomplete"
    return Trial(strategy, status, candidate.sheets_used, elapsed * 1000)


def fixed_strategy(_: Job) -> str:
    return FIXED_STRATEGY


def evaluate(jobs: list[Job], selector: Callable[[Job], str]) -> list[dict]:
    rows = []
    policies = {"fixed": fixed_strategy, "tree": selector}
    for index, job in enumerate(jobs):
        runs = {name: [] for name in policies}
        for repeat in range(REPEATS):
            # Alternate the first policy to reduce timing bias.
            names = ("fixed", "tree") if (index + repeat) % 2 == 0 else ("tree", "fixed")
            for name in names:
                runs[name].append(run_policy(job, policies[name]))

        row = {"job_id": job.job_id, "family": job.family, "job_seed": job.seed}
        for name, trials in runs.items():
            first = trials[0]
            row.update({
                f"{name}_strategy": first.strategy,
                f"{name}_status": first.status,
                f"{name}_sheets": first.sheets,
                f"{name}_median_ms": median(trial.elapsed_ms for trial in trials),
                f"{name}_stable": len({(t.strategy, t.status, t.sheets) for t in trials}) == 1,
            })

        # Extra search for a quality reference. This receives up to twice the policy budget.
        reference = [run_policy(job, lambda _, strategy=strategy: strategy) for strategy in CHOICES]
        complete = [trial for trial in reference if trial.status == "complete"]
        row["both_strategies_min_sheets"] = min((t.sheets for t in complete), default=None)
        row["both_strategies_total_ms"] = sum(t.elapsed_ms for t in reference)
        rows.append(row)
    return rows


def compare(rows: list[dict]) -> dict:
    pairs = [row["fixed_sheets"] - row["tree_sheets"] for row in rows
             if row["fixed_status"] == row["tree_status"] == "complete"]
    return {
        "jobs": len(rows),
        "fixed_complete": sum(row["fixed_status"] == "complete" for row in rows),
        "tree_complete": sum(row["tree_status"] == "complete" for row in rows),
        "tree_only_complete": sum(row["tree_status"] == "complete" and
                                  row["fixed_status"] != "complete" for row in rows),
        "fixed_only_complete": sum(row["fixed_status"] == "complete" and
                                   row["tree_status"] != "complete" for row in rows),
        "completed_by_both": len(pairs),
        "sheet_wins": sum(delta > 0 for delta in pairs),
        "sheet_ties": pairs.count(0),
        "sheet_losses": sum(delta < 0 for delta in pairs),
        "net_sheets_saved": sum(pairs),
    }


def recommendation(overall: dict, by_family: dict[str, dict], stable: bool) -> str:
    # Require repeatability across families, with no lost completions or family-level sheet regressions.
    families = by_family.values()
    improved = sum(item["tree_only_complete"] > 0 or item["net_sheets_saved"] > 0
                   for item in families)
    if (stable and overall["fixed_only_complete"] == 0 and improved >= 2
            and all(item["net_sheets_saved"] >= 0 for item in families)):
        return "Decision tree"
    return FIXED_STRATEGY


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmark-results/selector"))
    args = parser.parse_args()

    development = suite("development")
    measurements = [measure(job, strategy, BUDGET_SECONDS, REPEATS)
                    for job in development for strategy in CHOICES]
    examples = development_examples(development, measurements)
    depth, folds = choose_depth(examples, DEFAULT_SEED)
    tree = train_tree(examples, depth, DEFAULT_SEED)

    def select(job: Job) -> str:
        return str(tree.predict([order_features(job.parts, job.stock)])[0])

    rows = evaluate(suite("holdout"), select)
    overall = compare(rows)
    families = sorted({row["family"] for row in rows})
    by_family = {family: compare([row for row in rows if row["family"] == family])
                 for family in families}
    stable = all(row["tree_stable"] and row["fixed_stable"] for row in rows)
    effects = [
        row["job_id"] for row in rows
        if (row["fixed_status"] != row["tree_status"]
            or (row["fixed_status"] == row["tree_status"] == "complete"
                and row["fixed_sheets"] != row["tree_sheets"]))
    ]
    summary = {
        "seed": DEFAULT_SEED, "generator_version": GENERATOR_VERSION, "sklearn": sklearn.__version__,
        "development_jobs": len(development),
        "development_labels": Counter(example.label or "unlabeled" for example in examples),
        "development_fold_scores": [asdict(score) for score in folds],
        "tree_max_depth": depth, "features": FEATURE_NAMES, "fixed_strategy": FIXED_STRATEGY,
        "budget_seconds": BUDGET_SECONDS, "repeats": REPEATS, "overall": overall,
        "by_family": by_family, "stable": stable, "changed_outcomes": effects,
        "tree_picks": Counter(row["tree_strategy"] for row in rows),
        "fixed_statuses": Counter(row["fixed_status"] for row in rows),
        "tree_statuses": Counter(row["tree_status"] for row in rows),
        "fixed_median_ms": median(row["fixed_median_ms"] for row in rows),
        "tree_median_ms": median(row["tree_median_ms"] for row in rows),
        "both_strategies_complete": sum(row["both_strategies_min_sheets"] is not None for row in rows),
        "both_strategies_median_ms": median(row["both_strategies_total_ms"] for row in rows),
        "recommended_default": recommendation(overall, by_family, stable),
    }
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "holdout.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    (args.output / "tree.txt").write_text(export_text(tree, feature_names=list(FEATURE_NAMES)),
                                         encoding="utf-8")
    print(f"Held-out orders: {overall['jobs']} | Fixed completed: {overall['fixed_complete']} | "
          f"Tree completed: {overall['tree_complete']}")
    print(f"Sheet wins/ties/losses on jointly completed orders: "
          f"{overall['sheet_wins']}/{overall['sheet_ties']}/{overall['sheet_losses']}")
    print(f"Median elapsed: fixed {summary['fixed_median_ms']:.3f} ms | "
          f"tree {summary['tree_median_ms']:.3f} ms")
    print(f"Recommended default: {summary['recommended_default']}")
    print(f"Scorecard: {args.output / 'summary.json'}")


if __name__ == "__main__":
    main()
