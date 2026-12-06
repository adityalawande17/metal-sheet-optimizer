from dataclasses import replace
from decimal import Decimal
from pathlib import Path
import unittest

from src.jobs import Part, load_parts, load_stock
from src.optimizer import compare_layouts, pack_around_lock
from src.planning import StockOption, compare_batch, compare_stock, explain_unplaced
from src.planning import find_offcut, try_offcut


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class PlanningTests(unittest.TestCase):
    def setUp(self):
        self.parts = load_parts(EXAMPLES / "four_blanks.csv")
        self.stock = load_stock(EXAMPLES / "stock.json")

    def test_savings_and_order_identity_in_batch(self):
        result = compare_batch(self.parts[:2], self.parts[2:], self.stock)
        self.assertEqual(result.sheets_saved, 1)
        self.assertEqual({p.part.part_id for p in result.combined.layout.placements}, {"A:A", "B:B"})
        tight = compare_batch(self.parts[:2], self.parts[2:], replace(self.stock, available_sheets=1))
        self.assertTrue(tight.combined.validation.complete)
        self.assertIsNone(tight.sheets_saved)

    def test_stock_cost_requires_a_complete_layout(self):
        options = [StockOption(self.stock, Decimal("24.50")),
                   StockOption(replace(self.stock, available_sheets=0), Decimal("1"))]
        good, incomplete = compare_stock(self.parts, options)
        self.assertEqual(good.cost, Decimal("24.50"))
        self.assertEqual(good.unused_area_mm2, 78400)
        self.assertIsNone(incomplete.cost)

    def test_reuse_verified_strip_and_check_material(self):
        original = compare_layouts(self.parts, self.stock).baseline
        offcut = find_offcut(self.stock, original, 2, "order A, sheet 2")
        self.assertIsNotNone(offcut)
        self.assertEqual((offcut.width, offcut.height), (6000, 10000))
        result = try_offcut([self.parts[-1]], self.stock, offcut)
        self.assertTrue(result.complete)
        self.assertEqual(result.fresh_sheets_saved, 1)
        with self.assertRaisesRegex(ValueError, "grade and thickness"):
            try_offcut(self.parts, replace(self.stock, thickness=11), offcut)

    def test_lock_is_preserved_and_cannot_violate_bounds(self):
        part = self.parts[-1]
        candidate = pack_around_lock(self.parts, self.stock, part, 2, 6000, 100, 0)
        self.assertTrue(candidate.validation.complete)
        pinned = next(p for p in candidate.layout.placements if p.part == part)
        self.assertEqual((pinned.sheet, pinned.x, pinned.y, pinned.angle), (2, 6000, 100, 0))
        with self.assertRaisesRegex(ValueError, "outside usable"):
            pack_around_lock(self.parts, self.stock, part, 2, 0, 100, 0)

    def test_oversize_explanation_and_heuristic_limits(self):
        part = Part("wide", 1, 9810, 1000, (0,))
        message = explain_unplaced(part, self.stock, "")
        self.assertIn("981.0", message)
        self.assertIn("980.0", message)
        self.assertIn("found no position", explain_unplaced(self.parts[0], self.stock, ""))
