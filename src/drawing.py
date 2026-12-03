"""Draw one sheet at the same scale across layouts for the same stock."""

from xml.etree.ElementTree import Element, SubElement, tostring
from zlib import crc32

from .jobs import Stock
from .packing import Placement
from .placement_csv import millimetres


COLORS = ("#98ddd1", "#a9c8fa", "#ffd098", "#cfc3fa", "#afd9a2")


def sheet_svg(stock: Stock, placements: list[Placement], sheet: int) -> str:
    width, height = stock.width, stock.height
    span = max(width, height)
    pad = span * 0.045
    root = Element("svg", xmlns="http://www.w3.org/2000/svg", width="640", height="440",
                   viewBox=f"{-pad} {-pad} {width + 2 * pad} {height + 2 * pad}")
    SubElement(root, "title").text = f"Sheet {sheet}, {millimetres(width)} by {millimetres(height)} mm"
    SubElement(root, "rect", x="0", y="0", width=str(width), height=str(height),
               fill="#eaf0f5", stroke="#8295a7", **{"vector-effect": "non-scaling-stroke"})
    if stock.margin:
        margin = stock.margin
        SubElement(root, "rect", x=str(margin), y=str(margin), width=str(width - 2 * margin),
                   height=str(height - 2 * margin), fill="none", stroke="#8295a7",
                   **{"stroke-dasharray": "4 4", "vector-effect": "non-scaling-stroke"})

    for placement in placements:
        if placement.sheet != sheet:
            continue
        part = placement.part
        color = COLORS[crc32(part.part_id.encode()) % len(COLORS)]
        y = height - placement.y - placement.height
        rectangle = SubElement(root, "rect", x=str(placement.x), y=str(y),
                               width=str(placement.width), height=str(placement.height),
                               fill=color, stroke="#315369",
                               **{"vector-effect": "non-scaling-stroke"})
        label = "".join(c for c in part.copy_id if c.isprintable())
        SubElement(rectangle, "title").text = (
            f"{label} · {millimetres(placement.width)} × {millimetres(placement.height)} mm"
            f" · {placement.angle}°"
        )
        if label:
            font_size = min(span / 29, placement.width / (len(label) * 0.85),
                            placement.height * 0.55)
            SubElement(root, "text", x=str(placement.x + placement.width / 2),
                       y=str(y + placement.height / 2), fill="#102b42",
                       **{"font-family": "monospace", "font-size": str(font_size),
                          "font-weight": "bold", "text-anchor": "middle",
                          "dominant-baseline": "central"}).text = label
    return tostring(root, encoding="unicode")
