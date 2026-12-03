"""Read the placement table exported by the baseline."""

import csv
from pathlib import Path
from typing import TextIO

from .jobs import Part, grid_length
from .packing import Placement


FIELDS = ("part_id", "copy_number", "copy_id", "sheet", "x_mm", "y_mm",
          "width_mm", "height_mm", "angle_deg")


def millimetres(ticks: int) -> str:
    whole, tenth = divmod(ticks, 10)
    return f"{whole}.{tenth}"


def write_placements(stream: TextIO, placements: list[Placement]) -> None:
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(FIELDS)
    for p in placements:
        writer.writerow((p.part.part_id, p.part.copy_number, p.part.copy_id, p.sheet,
                         millimetres(p.x), millimetres(p.y), millimetres(p.width),
                         millimetres(p.height), p.angle))


def read_placements(path: Path, parts: list[Part]) -> list[Placement]:
    by_key = {(part.part_id, part.copy_number): part for part in parts}
    placements = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        try:
            header = reader.fieldnames or []
            if len(header) != len(FIELDS) or set(header) != set(FIELDS):
                raise ValueError(f"{path}: expected placement columns {', '.join(FIELDS)}")
            for row in reader:
                where = f"{path}, row {reader.line_num}"
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(f"{where}: wrong number of fields")
                integers = {}
                for field in ("copy_number", "sheet", "angle_deg"):
                    value = row[field].strip()
                    if not value.isascii() or not value.isdecimal():
                        raise ValueError(f"{where}, {field}: expected a nonnegative integer")
                    integers[field] = int(value)
                key = (row["part_id"], integers["copy_number"])
                part = by_key.get(key)
                if part is None:
                    raise ValueError(f"{where}: unknown part and copy number {key}")
                if row["copy_id"] != part.copy_id:
                    raise ValueError(f"{where}, copy_id: expected {part.copy_id}")
                x, y, w, h = (grid_length(row[field], f"{where}, {field}", allow_zero=True)
                              for field in ("x_mm", "y_mm", "width_mm", "height_mm"))
                placements.append(Placement(part, integers["sheet"], x, y, w, h,
                                            integers["angle_deg"]))
        except csv.Error as error:
            raise ValueError(f"{path}, CSV near row {reader.line_num}: {error}") from error
    return placements
