from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.jobs import load_parts, load_stock
from src.metrics import utilization_percent
from src.packing import pack_rows
from src.placement_csv import read_placements
from src.validation import validate


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.parts = load_parts(EXAMPLES / "four_blanks.csv")
        self.stock = load_stock(EXAMPLES / "stock.json")
        self.hand = read_placements(EXAMPLES / "four_blanks_hand.csv", self.parts)

    def test_saved_layouts(self):
        baseline = read_placements(EXAMPLES / "four_blanks_baseline.csv", self.parts)
        for placements, expected in [(baseline, 46.08), (self.hand, 92.16)]:
            result = validate(self.parts, self.stock, placements)
            self.assertTrue(result.complete, result)
            self.assertAlmostEqual(utilization_percent(self.parts, self.stock, placements, result),
                                   expected)

    def test_one_tick_short_of_required_gap(self):
        self.hand[1] = replace(self.hand[1], x=5999)
        result = validate(self.parts, self.stock, self.hand)
        self.assertIn("A1 and B1: gap 9.9 mm", " ".join(result.errors))
        self.assertIsNone(utilization_percent(self.parts, self.stock, self.hand, result))

    def test_duplicate_with_missing_copy(self):
        self.hand[2] = replace(self.hand[2], part=self.hand[0].part)
        result = validate(self.parts, self.stock, self.hand)
        self.assertIn("Duplicate copy A1", result.errors)
        self.assertEqual([p.copy_id for p in result.missing], ["A2"])

    def test_incomplete_demand_has_no_metric(self):
        stock = replace(self.stock, available_sheets=1)
        placements = pack_rows(self.parts, stock).placements
        result = validate(self.parts, stock, placements)
        self.assertFalse(result.errors)
        self.assertEqual([p.copy_id for p in result.missing], ["B2"])
        self.assertIsNone(utilization_percent(self.parts, stock, placements, result))

    def test_bounds_stock_rotation_and_dimensions(self):
        for change in [{"x": 99}, {"y": 99}, {"x": 4101}, {"y": 5101},
                       {"sheet": 0}, {"sheet": 3}, {"angle": 90}, {"width": 1}]:
            with self.subTest(change=change):
                first = replace(self.hand[0], **change)
                self.assertTrue(validate(self.parts, self.stock, [first]).errors)

    def test_rotated_part_exactly_on_upper_and_right_margins(self):
        part = replace(self.parts[0], angles=(0, 90))
        p = replace(self.hand[0], part=part, angle=90, width=4800, height=5800,
                    x=5100, y=4100)
        self.assertTrue(validate([part], self.stock, [p]).complete)
        forged = replace(p, part=replace(part, width=100), height=100)
        self.assertTrue(validate([part], self.stock, [forged]).errors)

    def test_zero_gap_allows_touch_but_rejects_overlap(self):
        stock = replace(self.stock, gap=0)
        self.hand[1] = replace(self.hand[1], x=5900)
        self.assertTrue(validate(self.parts, stock, self.hand).complete)
        self.hand[1] = replace(self.hand[1], x=5899)
        self.assertIn("overlap", " ".join(validate(self.parts, stock, self.hand).errors))

    def test_csv_copy_label_agrees_with_composite_identity(self):
        source = (EXAMPLES / "four_blanks_hand.csv").read_text()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "bad.csv"
            path.write_text(source.replace("A,2,A2", "A,2,A1"))
            with self.assertRaisesRegex(ValueError, "copy_id: expected A2"):
                read_placements(path, self.parts)
