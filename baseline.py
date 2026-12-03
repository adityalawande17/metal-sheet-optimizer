"""Plan rectangular blanks with a row-by-row baseline or MaxRects."""

import argparse
import csv
from dataclasses import replace
from pathlib import Path
import sys
from typing import TextIO

from src.jobs import load_parts, load_stock
from src.metrics import utilization_percent
from src.optimizer import compare_layouts
from src.packing import Placement, pack_rows
from src.placement_csv import FIELDS, read_placements
from src.validation import validate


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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("parts", type=Path, help="parts CSV")
    parser.add_argument("--stock", required=True, type=Path, help="stock profile JSON")
    parser.add_argument("--sheets", type=int, help="override available sheet count")
    parser.add_argument("--output", type=Path, help="also save placed copies as a CSV")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-layout", type=Path, help="validate a saved placement CSV")
    mode.add_argument("--optimize", action="store_true", help="compare MaxRects with the baseline")
    parser.add_argument("--time-limit", type=float, default=2.0,
                        help="MaxRects search budget in seconds (default: 2)")
    args = parser.parse_args()
    try:
        parts = load_parts(args.parts)
        stock = load_stock(args.stock)
        if args.sheets is not None:
            if args.sheets < 0:
                parser.error("--sheets must be nonnegative")
            stock = replace(stock, available_sheets=args.sheets)
        reasons = {}
        comparison = None
        if args.check_layout:
            placements = read_placements(args.check_layout, parts)
        elif args.optimize:
            comparison = compare_layouts(parts, stock, args.time_limit)
            placements = comparison.best.layout.placements
            reasons = dict(comparison.best.layout.unplaced)
        else:
            layout = pack_rows(parts, stock)
            placements = layout.placements
            reasons = dict(layout.unplaced)
        checked = comparison.best.validation if comparison else validate(parts, stock, placements)
        if checked.errors:
            for error in checked.errors:
                print(error, file=sys.stderr)
            for part in checked.missing:
                print(f"Missing copy {part.copy_id}", file=sys.stderr)
            return 2
        if args.output:
            inputs = (args.parts, args.stock, args.check_layout)
            if any(path and args.output.resolve() == path.resolve() for path in inputs):
                parser.error("--output must be different from the input files")
            with args.output.open("w", newline="", encoding="utf-8") as target:
                write_placements(target, placements)
    except (ValueError, OSError) as error:
        parser.exit(2, f"Error: {error}\n")

    used = len({p.sheet for p in placements})
    status = "Complete" if checked.complete else "Incomplete"
    print(f"{status} | {len(placements)}/{len(parts)} placed | "
          f"{used}/{stock.available_sheets} sheets used")
    utilization = utilization_percent(parts, stock, placements, checked)
    if comparison:
        baseline = comparison.baseline
        baseline_utilization = utilization_percent(parts, stock, baseline.layout.placements,
                                                   baseline.validation)
        if baseline_utilization is not None:
            print(f"Row-by-row baseline: {baseline.sheets_used} sheets | "
                  f"{baseline_utilization:.2f}% utilization")
        else:
            status_label = "invalid" if baseline.validation.errors else "incomplete"
            print(f"Row-by-row baseline: {status_label} | "
                  f"{len(baseline.layout.placements)}/{len(parts)} placed")
        print(f"Selected strategy: {comparison.best.name}")
        if comparison.timed_out:
            print("MaxRects search time limit reached; showing the best checked layout found.")
        if utilization is not None and baseline_utilization is not None:
            print(f"Sheets saved: {baseline.sheets_used - used}")
    if utilization is not None:
        print(f"Validated utilization: {utilization:.2f}%")
    write_placements(sys.stdout, placements)
    for part in checked.missing:
        reason = reasons.get(part, "missing from placement table")
        print(f"Unplaced {part.copy_id}: {reason}")
    return 0 if checked.complete else 1


if __name__ == "__main__":
    sys.exit(main())
