"""Stock alternatives, batch comparisons, and reusable rectangular offcuts."""

from dataclasses import dataclass, replace
from decimal import Decimal

from .jobs import Part, Stock
from .optimizer import Candidate, Rectangle, compare_layouts
from .placement_csv import millimetres


def explain_unplaced(part: Part, stock: Stock, reason: str) -> str:
    width, height = stock.width - 2 * stock.margin, stock.height - 2 * stock.margin
    sizes = [(part.width, part.height)] if 90 not in part.angles else [
        (part.width, part.height), (part.height, part.width)]
    if all(w > width or h > height for w, h in sizes):
        needed = " or ".join(f"{millimetres(w)} × {millimetres(h)} mm" for w, h in sizes)
        return (f"Permitted size {needed}; usable sheet {millimetres(width)} × "
                f"{millimetres(height)} mm after margins.")
    if not stock.available_sheets:
        return "Available sheet count is zero."
    if "time limit" in reason:
        return "The search reached its time limit before placing this copy."
    return "This strategy found no position on the available sheets with the specified clearances."


@dataclass(frozen=True)
class StockOption:
    stock: Stock
    price: Decimal


@dataclass(frozen=True)
class StockResult:
    option: StockOption
    candidate: Candidate
    cost: Decimal | None
    unused_area_mm2: float | None


def compare_stock(parts: list[Part], options: list[StockOption]) -> list[StockResult]:
    area = sum(part.width * part.height for part in parts)
    results = []
    for option in options:
        if not option.price.is_finite() or option.price < 0:
            raise ValueError("Sheet prices must be finite and nonnegative.")
        stock = option.stock
        if 2 * stock.margin >= min(stock.width, stock.height):
            raise ValueError(f"{stock.stock_id}: edge margin leaves no usable area.")
        candidate = compare_layouts(parts, stock).best
        cost = unused = None
        if candidate.validation.complete:
            cost = candidate.sheets_used * option.price
            unused = (candidate.sheets_used * stock.width * stock.height - area) / 100
        results.append(StockResult(option, candidate, cost, unused))
    return results


@dataclass(frozen=True)
class BatchResult:
    separate_a: Candidate
    separate_b: Candidate
    combined: Candidate
    parts: list[Part]
    sheets_saved: int | None


def compare_batch(first: list[Part], second: list[Part], stock: Stock) -> BatchResult:
    a = compare_layouts(first, stock).best
    b = compare_layouts(second, stock).best
    parts = [replace(part, part_id=f"{label}:{part.part_id}")
             for label, order in (("A", first), ("B", second)) for part in order]
    combined = compare_layouts(parts, stock).best
    separate_used = a.sheets_used + b.sheets_used
    saved = None
    if (a.validation.complete and b.validation.complete and combined.validation.complete
            and separate_used <= stock.available_sheets):
        saved = separate_used - combined.sheets_used
    return BatchResult(a, b, combined, parts, saved)


@dataclass(frozen=True)
class Offcut:
    identifier: str
    grade: str
    thickness: int
    region: Rectangle

    @property
    def width(self) -> int:
        return self.region.right - self.region.left

    @property
    def height(self) -> int:
        return self.region.top - self.region.bottom


def find_offcut(stock: Stock, candidate: Candidate, sheet: int, identifier: str) -> Offcut | None:
    placed = [p for p in candidate.layout.placements if p.sheet == sheet]
    if not candidate.validation.complete or not placed:
        return None
    right = max(p.x + p.width for p in placed) + stock.gap
    top = max(p.y + p.height for p in placed) + stock.gap
    strips = [Rectangle(right, 0, stock.width, stock.height),
              Rectangle(0, top, stock.width, stock.height)]
    useful = [r for r in strips if min(r.right - r.left, r.top - r.bottom) > 2 * stock.margin]
    if not useful:
        return None
    region = max(useful, key=lambda r: (r.right - r.left) * (r.top - r.bottom))
    return Offcut(identifier, stock.grade, stock.thickness, region)


@dataclass(frozen=True)
class OffcutTrial:
    offcut_stock: Stock
    partial: Candidate
    remaining: Candidate | None
    fresh_only: Candidate
    complete: bool
    fresh_sheets_saved: int | None


def try_offcut(parts: list[Part], stock: Stock, offcut: Offcut) -> OffcutTrial:
    if (offcut.grade, offcut.thickness) != (stock.grade, stock.thickness):
        raise ValueError("Offcut grade and thickness must match the selected stock.")
    if min(offcut.width, offcut.height) <= 2 * stock.margin:
        raise ValueError("The current edge margin leaves no usable area on this offcut.")
    reused = replace(stock, stock_id=offcut.identifier, width=offcut.width,
                     height=offcut.height, available_sheets=1)
    partial = compare_layouts(parts, reused).best
    missing = partial.validation.missing
    remainder = compare_layouts(missing, stock).best if missing else None
    fresh_only = compare_layouts(parts, stock).best
    complete = not missing or remainder.validation.complete
    fresh_sheets = remainder.sheets_used if remainder else 0
    saved = fresh_only.sheets_used - fresh_sheets if complete and fresh_only.validation.complete else None
    return OffcutTrial(reused, partial, remainder, fresh_only, complete, saved)
