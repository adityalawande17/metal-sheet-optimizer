from io import BytesIO
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from src.jobs import load_stock
from src.optimizer import compare_layouts
from src.order_draft import DEMO_ORDER, confirm_draft, request_draft


DRAFT = {
    "parts": [
        {"part_id": "A", "width_mm": 580, "height_mm": 480,
         "quantity": 2, "allowed_rotations_deg": "0"},
        {"part_id": "B", "width_mm": 380, "height_mm": 480,
         "quantity": 2, "allowed_rotations_deg": "0"},
    ],
    "stock": {"width_mm": 1000, "height_mm": 1000, "available_sheets": 1,
              "edge_margin_mm": 10, "part_gap_mm": 10},
    "questions": [],
}


class OrderDraftTests(unittest.TestCase):
    def test_structured_response_can_be_reviewed_and_optimized(self):
        response = {"status": "completed", "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": json.dumps(DRAFT)}]},
        ]}
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key", "OPENAI_ORDER_MODEL": ""}), patch(
            "src.order_draft.urlopen", return_value=BytesIO(json.dumps(response).encode())
        ) as send:
            draft = request_draft(DEMO_ORDER)
        body = json.loads(send.call_args.args[0].data)
        self.assertEqual(body["model"], "gpt-6-luna")
        self.assertTrue(body["text"]["format"]["strict"])
        self.assertFalse(body["store"])
        stock = load_stock(Path(__file__).resolve().parents[1] / "examples" / "stock.json")
        parts, stock = confirm_draft(draft["parts"], draft["stock"], stock)
        self.assertEqual(stock.available_sheets, 1)
        self.assertTrue(compare_layouts(parts, stock).best.validation.complete)

    def test_incomplete_draft_requires_the_user_to_fill_gap_and_rotation(self):
        stock = load_stock(Path(__file__).resolve().parents[1] / "examples" / "stock.json")
        with self.assertRaisesRegex(ValueError, "Part gap"):
            confirm_draft(DRAFT["parts"], {**DRAFT["stock"], "part_gap_mm": ""}, stock)
        incomplete = [{**DRAFT["parts"][0], "allowed_rotations_deg": None}]
        with self.assertRaisesRegex(ValueError, "allowed_rotations_deg"):
            confirm_draft(incomplete, DRAFT["stock"], stock)

    def test_refusal_cannot_be_treated_as_an_order(self):
        response = {"status": "completed", "output": [
            {"type": "message", "content": [{"type": "refusal", "refusal": "Example"}]},
        ]}
        with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}), patch(
            "src.order_draft.urlopen", return_value=BytesIO(json.dumps(response).encode())
        ):
            with self.assertRaisesRegex(ValueError, "usable order draft"):
                request_draft(DEMO_ORDER)
