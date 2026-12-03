"""Train a strategy selector using only features known before packing."""

from dataclasses import dataclass
from statistics import median

from sklearn.model_selection import LeaveOneGroupOut
from sklearn.tree import DecisionTreeClassifier

from src.jobs import Part, Stock
from src.optimizer import AREA_FIT, SHORT_SIDE_FIT

from .jobs import Job
from .run import Measurement


FIXED_STRATEGY = AREA_FIT
CHOICES = (FIXED_STRATEGY, SHORT_SIDE_FIT)
DEPTHS = (1, 2, 3)
FEATURE_NAMES = (
    "copy_count", "unique_sizes", "median_aspect_ratio", "max_aspect_ratio",
    "rotatable_fraction", "area_per_usable_sheet", "stock_area_pressure",
    "relative_gap",
)


def order_features(parts: list[Part], stock: Stock) -> tuple[float, ...]:
    count = len(parts)
    sizes = {(part.width, part.height) for part in parts}
    ratios = [max(part.width, part.height) / min(part.width, part.height) for part in parts]
    usable_width = stock.width - 2 * stock.margin
    usable_height = stock.height - 2 * stock.margin
    area_ratio = sum(part.width * part.height for part in parts) / (usable_width * usable_height)
    return (count, len(sizes), median(ratios), max(ratios),
            sum(90 in part.angles for part in parts) / count, area_ratio,
            area_ratio / max(stock.available_sheets, 1), stock.gap / usable_width)


@dataclass(frozen=True)
class DevelopmentExample:
    group: str
    features: tuple[float, ...]
    outcomes: dict[str, Measurement]

    @property
    def label(self) -> str | None:
        completed = [name for name in CHOICES if self.outcomes[name].status == "complete"]
        # Keep the fixed strategy on equal sheet counts. Sub-millisecond timing varies.
        return min(completed, key=lambda name: self.outcomes[name].sheets, default=None)


@dataclass(frozen=True)
class FoldScore:
    depth: int
    complete: int
    sheets_saved_vs_fixed: int


def development_examples(jobs: list[Job], rows: list[Measurement]) -> list[DevelopmentExample]:
    outcomes = {(row.job_id, row.strategy): row for row in rows}
    return [DevelopmentExample(job.family, order_features(job.parts, job.stock),
                               {name: outcomes[job.job_id, name] for name in CHOICES})
            for job in jobs]


def train_tree(examples: list[DevelopmentExample], depth: int, seed: int) -> DecisionTreeClassifier:
    labeled = [(example.features, label) for example in examples
               if (label := example.label) is not None]
    if not labeled:
        raise ValueError("No complete development orders are available for training")
    features, labels = zip(*labeled)
    tree = DecisionTreeClassifier(max_depth=depth, min_samples_leaf=5, random_state=seed)
    return tree.fit(features, labels)


def choose_depth(examples: list[DevelopmentExample], seed: int) -> tuple[int, list[FoldScore]]:
    """Hold out one development family at a time and score actual packing outcomes."""
    families = [example.group for example in examples]
    folds = list(LeaveOneGroupOut().split(examples, groups=families))
    scores = []
    for depth in DEPTHS:
        complete = saved = 0
        for train_indices, check_indices in folds:
            tree = train_tree([examples[i] for i in train_indices], depth, seed)
            check = [examples[i] for i in check_indices]
            picks = tree.predict([example.features for example in check])
            for example, pick in zip(check, picks, strict=True):
                candidate = example.outcomes[pick]
                fixed = example.outcomes[FIXED_STRATEGY]
                if candidate.status == "complete":
                    complete += 1
                    if fixed.status == "complete":
                        saved += fixed.sheets - candidate.sheets
        scores.append(FoldScore(depth, complete, saved))
    best = max(scores, key=lambda score: (score.complete, score.sheets_saved_vs_fixed, -score.depth))
    return best.depth, scores
