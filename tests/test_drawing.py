from dataclasses import replace
from pathlib import Path
import unittest
from xml.etree import ElementTree

from src.drawing import sheet_svg
from src.jobs import load_parts, load_stock
from src.placement_csv import read_placements


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
SVG = {"s": "http://www.w3.org/2000/svg"}


class DrawingTests(unittest.TestCase):
    def test_sheet_geometry_and_labels_match_placements(self):
        stock = load_stock(EXAMPLES / "stock.json")
        parts = load_parts(EXAMPLES / "four_blanks.csv")
        baseline = read_placements(EXAMPLES / "four_blanks_baseline.csv", parts)
        hand = read_placements(EXAMPLES / "four_blanks_hand.csv", parts)
        sheet = ElementTree.fromstring(sheet_svg(stock, baseline, 2))
        reference = ElementTree.fromstring(sheet_svg(stock, hand, 1))
        self.assertEqual(sheet.get("viewBox"), reference.get("viewBox"))
        self.assertEqual([label.text for label in sheet.findall("s:text", SVG)], ["B2"])
        drawing = sheet.findall("s:rect", SVG)[-1]
        placed = baseline[-1]
        self.assertEqual([int(drawing.get(key)) for key in ("x", "y", "width", "height")],
                         [placed.x, stock.height - placed.y - placed.height,
                          placed.width, placed.height])

    def test_uploaded_part_labels_are_escaped(self):
        stock = load_stock(EXAMPLES / "stock.json")
        parts = load_parts(EXAMPLES / "four_blanks.csv")
        placed = read_placements(EXAMPLES / "four_blanks_hand.csv", parts)[0]
        placed = replace(placed, part=replace(placed.part, part_id="<A&B>"))
        sheet = ElementTree.fromstring(sheet_svg(stock, [placed], 1))
        self.assertEqual(sheet.find("s:text", SVG).text, "<A&B>1")
