"""Run and score the development benchmark with no strategy fallback."""

import argparse
import csv
from dataclasses import asdict, dataclass, fields
from hashlib import sha256
from io import StringIO
import json
from math import ceil, isfinite
from pathlib import Path
import platform
from statistics import median

from src.metrics import utilization_percent
from src.optimizer import ROW_BY_ROW, STRATEGIES, run_strategy
from src.placement_csv import write_placements

from .jobs import DEFAULT_SEED, DEVELOPMENT, DEVELOPMENT_JOBS_PER_FAMILY, GENERATOR_VERSION
from .jobs import HOLDOUT, HOLDOUT_JOBS_PER_FAMILY, Job, suite


@dataclass(frozen=True)
class Measurement:
    job_id: str
    family: str
    job_seed: int
    strategy: str
    requested: int
    placed: int
    status: str
    sheets: int
    utilization_pct: float | None
    median_ms: float
    search_budget_s: float | None
    timed_out: bool
    fallback_used: bool
    layout_sha256: str
    stable: bool


def measure(job: Job, strategy: str, budget: float, repeats: int) -> Measurement:
    trials = [run_strategy(job.parts, job.stock, strategy, budget) for _ in range(repeats)]
    candidate, timed_out = trials[0]
    checked = candidate.validation
    status = "invalid" if checked.errors else "complete" if checked.complete else "incomplete"
    table = StringIO()
    write_placements(table, candidate.layout.placements)
    stable = all(run.layout == candidate.layout and run.validation == checked and expired == timed_out
                 for run, expired in trials)
    return Measurement(
        job.job_id, job.family, job.seed, strategy, len(job.parts), len(candidate.layout.placements),
        status, candidate.sheets_used,
        utilization_percent(job.parts, job.stock, candidate.layout.placements, checked),
        median(run.elapsed_seconds * 1000 for run, _ in trials),
        None if strategy == ROW_BY_ROW else budget, timed_out, False,
        sha256(table.getvalue().encode("utf-8")).hexdigest(), stable,
    )


def summarize(rows: list[Measurement]) -> dict:
    by_strategy = {name: {row.job_id: row for row in rows if row.strategy == name}
                   for name in STRATEGIES}
    baseline = by_strategy[ROW_BY_ROW]
    common = [job_id for job_id in baseline
              if all(jobs[job_id].status == "complete" for jobs in by_strategy.values())]
    stats = {}
    for strategy, jobs in by_strategy.items():
        paired = [baseline[key].sheets - row.sheets for key, row in jobs.items()
                  if row.status == baseline[key].status == "complete"]
        times = sorted(row.median_ms for row in jobs.values())
        stats[strategy] = {
            "jobs": len(jobs),
            "complete": sum(row.status == "complete" for row in jobs.values()),
            "incomplete": sum(row.status == "incomplete" for row in jobs.values()),
            "invalid": sum(row.status == "invalid" for row in jobs.values()),
            "timed_out": sum(row.timed_out for row in jobs.values()),
            "unstable": sum(not row.stable for row in jobs.values()),
            "paired_with_baseline": len(paired),
            "wins": sum(delta > 0 for delta in paired),
            "ties": paired.count(0),
            "losses": sum(delta < 0 for delta in paired),
            "net_sheets_saved_vs_baseline": sum(paired),
            "sheets_on_all_complete_jobs": sum(jobs[key].sheets for key in common),
            "median_ms": median(times),
            "p95_ms": times[ceil(len(times) * 0.95) - 1],
        }
    default = min(STRATEGIES, key=lambda name: (-stats[name]["complete"],
                                                stats[name]["sheets_on_all_complete_jobs"],
                                                stats[name]["median_ms"]))
    return {"jobs_completed_by_all": len(common), "fixed_strategy": default, "strategies": stats}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmark-results"))
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--time-limit", type=float, default=0.25, help="seconds per MaxRects run")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if not isfinite(args.time_limit) or args.time_limit < 0:
        parser.error("--time-limit must be finite and nonnegative")

    jobs = suite("development", args.seed)
    rows = [measure(job, strategy, args.time_limit, args.repeats)
            for job in jobs for strategy in STRATEGIES]
    summary = summarize(rows)
    summary.update({
        "split": "development",
        "seed": args.seed,
        "generator_version": GENERATOR_VERSION,
        "development_families": [asdict(family) for family in DEVELOPMENT],
        "development_jobs_per_family": DEVELOPMENT_JOBS_PER_FAMILY,
        "holdout_families": [asdict(family) for family in HOLDOUT],
        "holdout_jobs_per_family": HOLDOUT_JOBS_PER_FAMILY,
        "repeats": args.repeats,
        "maxrects_search_budget_s": args.time_limit,
        "runtime_includes_validation": True,
        "platform": platform.platform(),
        "processor": platform.processor(),
        "python": platform.python_version(),
    })
    args.output.mkdir(parents=True, exist_ok=True)
    with (args.output / "development.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[field.name for field in fields(Measurement)])
        writer.writeheader()
        writer.writerows(asdict(row) for row in rows)
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(f"{len(jobs)} development jobs | {summary['jobs_completed_by_all']} completed by all")
    for name, stats in summary["strategies"].items():
        print(f"{name:24} {stats['complete']:>2}/{stats['jobs']} complete | "
              f"{stats['wins']}/{stats['ties']}/{stats['losses']} wins/ties/losses | "
              f"{stats['net_sheets_saved_vs_baseline']} net sheets saved | "
              f"{stats['median_ms']:.3f} ms median")
    print(f"Best fixed strategy: {summary['fixed_strategy']}")
    print(f"Scorecard: {args.output / 'summary.json'}")


if __name__ == "__main__":
    main()
