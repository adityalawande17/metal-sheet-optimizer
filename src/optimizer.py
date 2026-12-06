"""Find and compare rectangular layouts using two MaxRects strategies."""

from dataclasses import dataclass
from math import isfinite
from time import monotonic

from .jobs import Part, Stock
from .packing import Layout, Placement, pack_rows
from .validation import Validation, validate


ROW_BY_ROW = "Row-by-row"
SHORT_SIDE_FIT = "MaxRects short-side fit"
AREA_FIT = "MaxRects area fit"
STRATEGIES = (ROW_BY_ROW, SHORT_SIDE_FIT, AREA_FIT)


@dataclass(frozen=True)
class Rectangle:
    left: int
    bottom: int
    right: int
    top: int

    def contains(self, other: "Rectangle") -> bool:
        return (self.left <= other.left and self.bottom <= other.bottom
                and self.right >= other.right and self.top >= other.top)

    def subtract(self, used: "Rectangle") -> list["Rectangle"]:
        if (used.right <= self.left or used.left >= self.right
                or used.top <= self.bottom or used.bottom >= self.top):
            return [self]
        strips = [
            Rectangle(self.left, self.bottom, used.left, self.top),
            Rectangle(used.right, self.bottom, self.right, self.top),
            Rectangle(self.left, self.bottom, self.right, used.bottom),
            Rectangle(self.left, used.top, self.right, self.top),
        ]
        return [r for r in strips if r.left < r.right and r.bottom < r.top]


@dataclass(frozen=True)
class Candidate:
    name: str
    layout: Layout
    validation: Validation
    elapsed_seconds: float = 0.0

    @property
    def sheets_used(self) -> int:
        return len({placement.sheet for placement in self.layout.placements})


@dataclass(frozen=True)
class Comparison:
    baseline: Candidate
    best: Candidate
    attempts: tuple[Candidate, ...]
    timed_out: bool


class SearchTimeout(Exception):
    pass


def _check_deadline(deadline: float) -> None:
    if monotonic() >= deadline:
        raise SearchTimeout


def _best_position(sheets: dict[int, list[Rectangle]], orientations: list[tuple[int, int, int]],
                   by_area: bool, deadline: float) -> tuple[int, Rectangle, int] | None:
    best = best_score = None
    for sheet, regions in sheets.items():
        for region in regions:
            _check_deadline(deadline)
            width = region.right - region.left
            height = region.top - region.bottom
            for w, h, angle in orientations:
                if w > width or h > height:
                    continue
                short, long = sorted((width - w, height - h))
                fit = (width * height - w * h, short) if by_area else (short, long)
                score = (*fit, sheet, region.bottom, region.left, angle)
                if best_score is None or score < best_score:
                    best_score = score
                    best = (sheet, Rectangle(region.left, region.bottom,
                                             region.left + w, region.bottom + h), angle)
    return best


def _free_after_placement(regions: list[Rectangle], used: Rectangle,
                          deadline: float) -> list[Rectangle]:
    distinct = {}
    for region in regions:
        _check_deadline(deadline)
        for remaining in region.subtract(used):
            distinct[remaining] = None
    maximal = []
    for region in distinct:
        _check_deadline(deadline)
        if not any(other != region and other.contains(region) for other in distinct):
            maximal.append(region)
    return maximal


def _pack(parts: list[Part], stock: Stock, by_area: bool, deadline: float,
          locked: Placement | None = None) -> tuple[Layout, bool]:
    def order(part: Part) -> tuple[int, str, int]:
        # Best area fit uses longest side first, short-side fit uses largest area first.
        size = max(part.width, part.height) if by_area else part.width * part.height
        return -size, part.part_id, part.copy_number

    ordered = sorted((part for part in parts if locked is None or part != locked.part), key=order)
    # Inflate parts and the usable bin by the same gap on the right and top.
    # This enforces inter-part spacing while allowing an exact edge-margin fit.
    empty = Rectangle(stock.margin, stock.margin, stock.width - stock.margin + stock.gap,
                      stock.height - stock.margin + stock.gap)
    sheets: dict[int, list[Rectangle]] = {}
    layout = Layout([], [])
    if locked is not None:
        reserved = Rectangle(locked.x, locked.y, locked.x + locked.width + stock.gap,
                             locked.y + locked.height + stock.gap)
        sheets[locked.sheet] = empty.subtract(reserved)
        layout.placements.append(locked)
    for index, part in enumerate(ordered):
        try:
            _check_deadline(deadline)
            orientations = []
            for angle in part.angles:
                w, h = (part.width, part.height) if angle == 0 else (part.height, part.width)
                if w <= stock.width - 2 * stock.margin and h <= stock.height - 2 * stock.margin:
                    orientations.append((w + stock.gap, h + stock.gap, angle))
            if not orientations:
                layout.unplaced.append((part, "too large for stock in every permitted orientation"))
                continue
            position = _best_position(sheets, orientations, by_area, deadline)
            if position is None and len(sheets) < stock.available_sheets:
                new_sheet = next(number for number in range(1, len(sheets) + 2)
                                 if number not in sheets)
                position = _best_position({new_sheet: [empty]}, orientations, by_area, deadline)
                assert position is not None  # Orientations fit empty stock.
                sheets[new_sheet] = [empty]
            if position is None:
                layout.unplaced.append((part, "MaxRects found no space on available sheets"))
                continue
            sheet, used, angle = position
            sheets[sheet] = _free_after_placement(sheets[sheet], used, deadline)
            layout.placements.append(Placement(part, sheet, used.left, used.bottom,
                                               used.right - used.left - stock.gap,
                                               used.top - used.bottom - stock.gap, angle))
        except SearchTimeout:
            layout.unplaced.extend((pending, "MaxRects search time limit reached")
                                   for pending in ordered[index:])
            return layout, True
    return layout, False


def _run_strategy(parts: list[Part], stock: Stock, strategy: str,
                  deadline: float) -> tuple[Candidate, bool]:
    started = monotonic()
    if strategy == ROW_BY_ROW:
        layout = pack_rows(parts, stock)
        timed_out = False
    else:
        layout, timed_out = _pack(parts, stock, strategy == AREA_FIT, deadline)
    checked = validate(parts, stock, layout.placements)
    return Candidate(strategy, layout, checked, monotonic() - started), timed_out


def run_strategy(parts: list[Part], stock: Stock, strategy: str,
                 time_limit: float = 2.0) -> tuple[Candidate, bool]:
    """Run one strategy independently, with a search deadline for MaxRects."""
    if strategy not in STRATEGIES:
        raise ValueError(f"Unknown packing strategy: {strategy}")
    if not isfinite(time_limit) or time_limit < 0:
        raise ValueError("time limit must be a finite nonnegative number")
    return _run_strategy(parts, stock, strategy, monotonic() + time_limit)


def compare_layouts(parts: list[Part], stock: Stock, time_limit: float = 2.0) -> Comparison:
    """Budget the MaxRects search and retain a checked baseline as fallback."""
    if not isfinite(time_limit) or time_limit < 0:
        raise ValueError("time limit must be a finite nonnegative number")

    baseline, _ = _run_strategy(parts, stock, ROW_BY_ROW, 0)
    attempts = []
    deadline = monotonic() + time_limit
    timed_out = False
    for strategy in STRATEGIES[1:]:
        if monotonic() >= deadline:
            timed_out = True
            break
        candidate, timed_out = _run_strategy(parts, stock, strategy, deadline)
        attempts.append(candidate)
        if timed_out:
            break

    valid = [candidate for candidate in [baseline, *attempts] if not candidate.validation.errors]
    if not valid:
        raise ValueError("No layout passed validation")
    best = max(valid, key=lambda candidate: (len(candidate.layout.placements),
                                            -candidate.sheets_used))
    return Comparison(baseline, best, tuple(attempts), timed_out)


def pack_around_lock(parts: list[Part], stock: Stock, part: Part, sheet: int,
                     x: int, y: int, angle: int) -> Candidate:
    if part not in parts:
        raise ValueError("Select a copy from the current order.")
    w, h = (part.height, part.width) if angle == 90 else (part.width, part.height)
    locked = Placement(part, sheet, x, y, w, h, angle)
    initial = validate(parts, stock, [locked])
    if initial.errors:
        raise ValueError("\n".join(initial.errors))
    started = monotonic()
    candidates = []
    deadline = started + 2.0
    for strategy in STRATEGIES[1:]:
        begin = monotonic()
        layout, expired = _pack(parts, stock, strategy == AREA_FIT, deadline, locked)
        checked = validate(parts, stock, layout.placements)
        if not checked.errors:
            candidates.append(Candidate(strategy, layout, checked, monotonic() - begin))
        if expired:
            break
    if not candidates:
        raise ValueError("No locked layout passed validation.")
    return max(candidates, key=lambda result: (len(result.layout.placements), -result.sheets_used))
