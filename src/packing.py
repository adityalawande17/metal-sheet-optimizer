"""Deterministic next-fit shelf baseline for rectangular blanks."""

from dataclasses import dataclass

from .jobs import Part, Stock


@dataclass(frozen=True)
class Placement:
    part: Part
    sheet: int
    x: int
    y: int
    width: int
    height: int
    angle: int


@dataclass
class Layout:
    placements: list[Placement]
    unplaced: list[tuple[Part, str]]


def first_fit(orientations: list[tuple[int, int, int]], width: int, height: int):
    for w, h, angle in orientations:
        if w <= width and h <= height:
            return w, h, angle
    return None


def pack_rows(parts: list[Part], stock: Stock) -> Layout:
    left = bottom = stock.margin
    right = stock.width - stock.margin
    top = stock.height - stock.margin
    sheet, x, y, row_height = 1, left, bottom, 0
    result = Layout([], [])

    for part in parts:
        orientations = []
        for angle in part.angles:
            w, h = (part.width, part.height) if angle == 0 else (part.height, part.width)
            if left + w <= right and bottom + h <= top:
                orientations.append((w, h, angle))
        if not orientations:
            result.unplaced.append((part, "too large for stock in every permitted orientation"))
            continue
        fit = first_fit(orientations, right - x, top - y)
        if fit is None:
            x, y = left, y + row_height + stock.gap
            row_height = 0
            fit = first_fit(orientations, right - x, top - y)
        if fit is None:
            sheet += 1
            x, y, row_height = left, bottom, 0
            fit = orientations[0]  # Every retained orientation fits an empty sheet.
        if sheet > stock.available_sheets:
            result.unplaced.append((part, "row-by-row baseline exhausted available sheets"))
            continue
        w, h, angle = fit
        result.placements.append(Placement(part, sheet, x, y, w, h, angle))
        x += w + stock.gap
        row_height = max(row_height, h)
    return result
