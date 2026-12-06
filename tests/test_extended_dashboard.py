from importlib.util import find_spec
from pathlib import Path
import unittest
from unittest.mock import patch

from test_order_draft import DRAFT


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(find_spec("streamlit"), "Streamlit is required for dashboard tests")
class ExtendedDashboardTests(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest

        self.app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        self.assertFalse(self.app.exception)

    def widget(self, kind, label):
        return next(item for item in getattr(self.app, kind) if item.label == label)

    def click(self, label):
        self.widget("button", label).click().run()
        self.assertFalse(self.app.exception)

    def test_stock_costs_and_a_placement_lock(self):
        self.click("Compare stock costs")
        self.assertTrue(any("Lowest cost" in item.value for item in self.app.success))
        self.widget("radio", "Planner task").set_value("Lock a placement").run()
        self.click("Pack around locked copy")
        self.assertTrue(any("A1 locked on sheet 1" in item.value for item in self.app.text))

    def test_batches_preserve_order_ids(self):
        self.widget("radio", "Planner task").set_value("Batch orders").run()
        second = b"part_id,width_mm,height_mm,quantity,allowed_rotations_deg\nA,100,100,1,0\n"
        self.widget("file_uploader", "Second order CSV").set_value(
            ("other.csv", second, "text/csv")).run()
        self.app.checkbox[0].set_value(True).run()
        self.click("Compare separate and combined runs")
        result = self.app.session_state["batch-result"][1]
        self.assertIn("B:A", {p.part.part_id for p in result.combined.layout.placements})

    def test_offcut_survives_loading_a_second_order_and_can_be_consumed(self):
        self.widget("radio", "Planner task").set_value("Offcuts").run()
        self.widget("selectbox", "Source layout").set_value("Baseline").run()
        self.widget("selectbox", "Source sheet").set_value(2)
        self.widget("text_input", "Source job reference").set_value("Run A").run()
        self.click("Confirm and save available offcut")
        second = b"part_id,width_mm,height_mm,quantity,allowed_rotations_deg\nC,380,480,1,0\n"
        self.widget("file_uploader", "Parts CSV").set_value(("run-b.csv", second, "text/csv")).run()
        self.click("Run comparison")
        self.widget("radio", "Planner task").set_value("Offcuts").run()
        self.click("Try saved offcut")
        self.assertEqual(self.widget("metric", "Fresh sheets saved").value, "1")
        self.click("Mark offcut used")
        self.assertEqual(self.app.session_state["offcut-inventory"], {})

    def test_llm_draft_requires_review_then_runs_through_optimizer(self):
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}), patch(
            "order_draft_ui.request_draft", return_value=DRAFT
        ) as request:
            self.widget("radio", "Order entry").set_value("Describe your order").run()
            self.widget("text_area", "Order description").set_value("Four-blank demo").run()
            self.click("Draft order")
            self.assertFalse(self.app.metric)
            self.click("Confirm reviewed order")
            self.assertFalse(self.app.metric)
            self.click("Run comparison")
        request.assert_called_once_with("Four-blank demo")
        self.assertEqual([m.value for m in self.app.metric if m.label == "Copies placed"],
                         ["3 / 4", "4 / 4"])
