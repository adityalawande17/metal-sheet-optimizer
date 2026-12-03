"""Check reported placements against the order on its integer geometry grid."""

from collections import defaultdict
from dataclasses import dataclass

from .jobs import Part, Stock
from .packing import Placement


@dataclass
class Validation:
    errors: list[str]
    missing: list[Part]

    @property
    def complete(self) -> bool:
        return not self.errors and not self.missing


def validate(parts: list[Part], stock: Stock, placements: list[Placement]) -> Validation:
    requested = {(part.part_id, part.copy_number): part for part in parts}
    seen = set()
    errors = []
    sheets = defaultdict(list)
    for p in placements:
        key = (p.part.part_id, p.part.copy_number)
        part = requested.get(key)
        if part is None:
            errors.append(f"Unknown copy {p.part.copy_id}")
            continue
        if key in seen:
            errors.append(f"Duplicate copy {part.copy_id}")
        seen.add(key)
        if not 1 <= p.sheet <= stock.available_sheets:
            errors.append(f"{part.copy_id}: sheet {p.sheet} is outside available stock")
        if p.angle not in part.angles:
            errors.append(f"{part.copy_id}: rotation {p.angle} is not permitted")
            continue
        w, h = (part.width, part.height) if p.angle == 0 else (part.height, part.width)
        if (p.width, p.height) != (w, h):
            errors.append(f"{part.copy_id}: placed dimensions disagree with order and rotation")
        right, top = p.x + w, p.y + h
        if (p.x < stock.margin or p.y < stock.margin or
                right > stock.width - stock.margin or top > stock.height - stock.margin):
            errors.append(f"{part.copy_id}: outside usable sheet bounds")
        for other, left, bottom, other_right, other_top in sheets[p.sheet]:
            separation = max(p.x - other_right, left - right, p.y - other_top, bottom - top)
            if separation < stock.gap:
                detail = "overlap" if separation < 0 else f"gap {separation / 10:g} mm"
                errors.append(f"Sheet {p.sheet}, {other} and {part.copy_id}: {detail}; "
                              f"required gap {stock.gap / 10:g} mm")
        sheets[p.sheet].append((part.copy_id, p.x, p.y, right, top))
    return Validation(errors, [part for key, part in requested.items() if key not in seen])
