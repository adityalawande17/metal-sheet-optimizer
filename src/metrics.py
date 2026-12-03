"""Material accounting for complete, checked layouts."""

from .jobs import Part, Stock
from .packing import Placement
from .validation import Validation


def utilization_percent(parts: list[Part], stock: Stock, placements: list[Placement],
                        validation: Validation) -> float | None:
    if not validation.complete:
        return None
    sheet_count = len({p.sheet for p in placements})
    finished_area = sum(part.width * part.height for part in parts)
    return 100 * finished_area / (sheet_count * stock.width * stock.height)
