from importlib.util import find_spec
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(find_spec("streamlit"), "Streamlit is required for dashboard tests")
class DashboardTests(unittest.TestCase):
    def setUp(self):
        from streamlit.testing.v1 import AppTest

        self.app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
        self.assertFalse(self.app.exception)

    def test_sample_comparison_and_sheet_switch(self):
        self.assertIn("Sheets saved: 1", self.app.success[0].value)
        self.assertIn("46.08%", [metric.value for metric in self.app.metric])
        self.assertIn("92.16%", [metric.value for metric in self.app.metric])
        self.assertEqual(len(self.app.image), 2)
        self.app.selectbox[0].set_value(2).run()
        self.assertFalse(self.app.exception)
        self.assertIn("Sheet 2 is unused", " ".join(caption.value for caption in self.app.caption))
        self.assertEqual(self.app.dataframe[1].value["Copy"].tolist(), ["B2"])

    def test_one_sheet_reports_missing_baseline_copy(self):
        count = next(field for field in self.app.number_input if field.label == "Available sheets")
        count.set_value(1)
        self.run_comparison()
        self.assertFalse(self.app.exception)
        self.assertEqual(self.app.metric[1].value, "3 / 4")
        self.assertEqual(self.app.metric[4].value, "4 / 4")
        self.assertTrue(any(text.value.startswith("B2") for text in self.app.text))

    def test_bad_stock_clears_stale_results(self):
        margin = next(field for field in self.app.number_input if field.label == "Edge margin (mm)")
        margin.set_value(500.0)
        self.run_comparison()
        self.assertFalse(self.app.exception)
        self.assertIn("no usable area", self.app.error[0].value)
        self.assertFalse(self.app.metric)

    def test_upload_replaces_sample_after_submission(self):
        file = ROOT / "examples" / "four_blanks_wider.csv"
        self.app.file_uploader[0].set_value((file.name, file.read_bytes(), "text/csv")).run()
        self.assertFalse(self.app.exception)
        self.assertFalse(self.app.metric)
        self.run_comparison()
        self.assertFalse(self.app.exception)
        self.assertIn("Both layouts complete the order in 2 sheets", self.app.info[0].value)
        self.assertEqual(len(self.app.download_button), 4)

    def run_comparison(self):
        next(button for button in self.app.form_submit_button
             if button.label == "Run comparison").click().run()
