import io
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from baseline import write_placements
from src.jobs import Part, Stock, load_parts, load_stock
from src.packing import pack_rows


ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
HEADER = "part_id,width_mm,height_mm,quantity,allowed_rotations_deg\n"


class BaselineTests(unittest.TestCase):
    def test_two_sheet_fixture_matches_saved_placements(self):
        result = pack_rows(load_parts(EXAMPLES / "four_blanks.csv"),
                           load_stock(EXAMPLES / "stock.json"))
        self.assertFalse(result.unplaced)
        stream = io.StringIO()
        write_placements(stream, result.placements)
        self.assertEqual(stream.getvalue(),
                         (EXAMPLES / "four_blanks_baseline.csv").read_text(encoding="utf-8"))

    def test_one_sheet_cli_reports_b2(self):
        run = subprocess.run(
            [sys.executable, "baseline.py", "examples/four_blanks.csv", "--stock",
             "examples/stock.json", "--sheets", "1"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(run.returncode, 1)
        self.assertIn("3/4 placed", run.stdout)
        self.assertIn("Unplaced B2:", run.stdout)

    def test_zero_quantity_and_off_grid_dimensions_identify_row_and_field(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "parts.csv"
            for row, field in [("A,12,10,0,0", "quantity"), ("A,12.01,10,1,0", "width_mm")]:
                with self.subTest(field=field):
                    path.write_text(HEADER + row, encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, f"row 2, {field}"):
                        load_parts(path)

    def test_exact_rotated_fit_and_oversized_copy(self):
        stock = Stock("demo", "sample", 10, 120, 80, 1, 10, 5)
        locked = Part("A", 1, 60, 100, (0,))
        rotatable = Part("B", 1, 60, 100, (0, 90))
        layout = pack_rows([locked, rotatable], stock)
        self.assertEqual([p for p, _ in layout.unplaced], [locked])
        placed, = layout.placements
        self.assertEqual((placed.x, placed.y, placed.width, placed.height, placed.angle),
                         (10, 10, 100, 60, 90))

    def test_new_row_clears_tallest_part_in_previous_row(self):
        stock = Stock("demo", "sample", 10, 200, 200, 1, 0, 10)
        parts = [Part("A", 1, 90, 100, (0,)), Part("B", 1, 90, 30, (0,)),
                 Part("C", 1, 100, 90, (0,))]
        layout = pack_rows(parts, stock)
        self.assertFalse(layout.unplaced)
        self.assertEqual([(p.x, p.y) for p in layout.placements], [(0, 0), (100, 0), (0, 110)])

    def test_zero_stock_accounts_for_every_copy(self):
        stock = Stock("demo", "sample", 10, 120, 80, 0, 0, 0)
        parts = [Part("A", i, 10, 10, (0,)) for i in (1, 2)]
        result = pack_rows(parts, stock)
        self.assertFalse(result.placements)
        self.assertEqual([p for p, _ in result.unplaced], parts)
