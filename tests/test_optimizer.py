from dataclasses import replace
from pathlib import Path
import unittest

from src.jobs import Part, Stock, load_parts, load_stock
from src.optimizer import compare_layouts


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class OptimizerTests(unittest.TestCase):
    def setUp(self):
        self.stock = load_stock(EXAMPLES / "stock.json")
        self.parts = load_parts(EXAMPLES / "four_blanks.csv")

    def test_both_strategies_find_a_checked_single_sheet(self):
        result = compare_layouts(self.parts, self.stock)
        self.assertEqual(result.baseline.sheets_used, 2)
        self.assertEqual(result.best.sheets_used, 1)
        self.assertEqual(len(result.attempts), 2)
        for candidate in result.attempts:
            self.assertTrue(candidate.validation.complete)
            self.assertEqual(candidate.sheets_used, 1)
        repeated = compare_layouts(self.parts, self.stock).best
        self.assertEqual((repeated.name, repeated.layout), (result.best.name, result.best.layout))

    def test_completes_with_only_one_sheet_available(self):
        result = compare_layouts(self.parts, replace(self.stock, available_sheets=1))
        self.assertFalse(result.baseline.validation.complete)
        self.assertTrue(result.best.validation.complete)

    def test_wider_blanks_require_two_sheets(self):
        parts = load_parts(EXAMPLES / "four_blanks_wider.csv")
        result = compare_layouts(parts, self.stock)
        self.assertTrue(result.best.validation.complete)
        self.assertEqual(result.best.sheets_used, 2)
        self.assertEqual(result.baseline.sheets_used, 2)

    def test_zero_budget_uses_checked_baseline(self):
        result = compare_layouts(self.parts, self.stock, time_limit=0)
        self.assertTrue(result.timed_out)
        self.assertFalse(result.attempts)
        self.assertEqual(result.best, result.baseline)

    def test_exact_margin_after_rotation_with_nonzero_gap(self):
        stock = Stock("demo", "sample", 10, 120, 80, 1, 10, 5)
        parts = [Part("A", 1, 60, 100, (0, 90))]
        result = compare_layouts(parts, stock)
        for candidate in result.attempts:
            self.assertTrue(candidate.validation.complete)
            p, = candidate.layout.placements
            self.assertEqual((p.x, p.y, p.width, p.height, p.angle), (10, 10, 100, 60, 90))
