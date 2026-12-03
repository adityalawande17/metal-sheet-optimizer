"""Read millimetres at the boundary. Store lengths as integer tenths of a millimetre."""

import csv
from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import TextIO


@dataclass(frozen=True)
class Part:
    part_id: str
    copy_number: int
    width: int
    height: int
    angles: tuple[int, ...]

    @property
    def copy_id(self) -> str:
        # Keep a delimiter for IDs ending in digits, so A11 and A1#1 stay distinct.
        separator = "#" if self.part_id[-1].isdigit() or "#" in self.part_id else ""
        return f"{self.part_id}{separator}{self.copy_number}"


@dataclass(frozen=True)
class Stock:
    stock_id: str
    grade: str
    thickness: int
    width: int
    height: int
    available_sheets: int
    margin: int
    gap: int


def grid_length(value: object, field: str, *, allow_zero: bool = False) -> int:
    match = re.fullmatch(r"([0-9]+)(?:\.([0-9])0*)?", str(value).strip())
    if not match:
        raise ValueError(f"{field}: enter millimetres on a 0.1 mm grid")
    whole, tenth = match.groups()
    ticks = 10 * int(whole) + int(tenth or 0)
    if ticks == 0 and not allow_zero:
        raise ValueError(f"{field}: must be positive")
    return ticks


def load_parts(path: Path) -> list[Part]:
    with path.open(encoding="utf-8-sig", newline="") as source:
        return parse_parts(source, str(path))


def parse_parts(source: TextIO, name: str) -> list[Part]:
    fields = {"part_id", "width_mm", "height_mm", "quantity", "allowed_rotations_deg"}
    parts = []
    seen = set()
    reader = csv.DictReader(source, strict=True)
    try:
        header = reader.fieldnames or []
        if set(header) != fields or len(header) != len(fields):
            raise ValueError(f"{name}, row 1: expected columns {', '.join(sorted(fields))}")
        for row in reader:
            where = f"{name}, row {reader.line_num}"
            if None in row:
                raise ValueError(f"{where}: extra CSV field")
            for key, value in row.items():
                if value is None or not value.strip():
                    raise ValueError(f"{where}, {key}: required")
            part_id = row["part_id"].strip()
            if part_id in seen:
                raise ValueError(f"{where}, part_id: duplicate {part_id!r}")
            seen.add(part_id)
            width = grid_length(row["width_mm"], f"{where}, width_mm")
            height = grid_length(row["height_mm"], f"{where}, height_mm")
            quantity = row["quantity"].strip()
            if not re.fullmatch(r"[0-9]+", quantity) or int(quantity) < 1:
                raise ValueError(f"{where}, quantity: enter a positive integer")
            rotation = row["allowed_rotations_deg"].strip()
            if rotation not in ("0", "0|90"):
                raise ValueError(f"{where}, allowed_rotations_deg: use 0 or 0|90")
            angles = (0,) if rotation == "0" else (0, 90)
            for number in range(1, int(quantity) + 1):
                parts.append(Part(part_id, number, width, height, angles))
    except csv.Error as error:
        raise ValueError(f"{name}, CSV near row {reader.line_num}: {error}") from error
    if not parts:
        raise ValueError(f"{name}: at least one part row is required")
    return parts


def load_stock(path: Path) -> Stock:
    with path.open(encoding="utf-8-sig") as source:
        data = json.load(source, parse_float=str)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected a stock profile object")
    for key in ("stock_id", "grade"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"{path}, {key}: enter a nonempty name")
    sheets = data.get("available_sheets")
    if type(sheets) is not int or sheets < 0:
        raise ValueError(f"{path}, available_sheets: enter a nonnegative integer")

    def length(key: str, allow_zero: bool = False) -> int:
        return grid_length(data.get(key), f"{path}, {key}", allow_zero=allow_zero)

    stock = Stock(data["stock_id"], data["grade"], length("thickness_mm"),
                  length("width_mm"), length("height_mm"), sheets,
                  length("edge_margin_mm", True), length("part_gap_mm", True))
    if 2 * stock.margin >= min(stock.width, stock.height):
        raise ValueError(f"{path}, edge_margin_mm: margins consume the entire usable sheet")
    return stock
