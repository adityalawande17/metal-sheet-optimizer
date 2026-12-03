from pathlib import Path
import unittest

from benchmarks.jobs import Job
from benchmarks.run import measure, summarize
from src.jobs import load_parts, load_stock
from src.optimizer import AREA_FIT, ROW_BY_ROW, SHORT_SIDE_FIT, STRATEGIES


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class BenchmarkScorecardTests(unittest.TestCase):
    def test_timeouts_do_not_count_as_sheet_savings(self):
        job = Job("check", "fixture", 1, load_parts(EXAMPLES / "four_blanks.csv"),
                  load_stock(EXAMPLES / "stock.json"))
        rows = [measure(job, method, 0 if method == AREA_FIT else 2, repeats=2)
                for method in STRATEGIES]
        score = summarize(rows)
        self.assertEqual(score["jobs_completed_by_all"], 0)
        self.assertEqual(score["strategies"][SHORT_SIDE_FIT]["wins"], 1)
        area = score["strategies"][AREA_FIT]
        self.assertEqual((area["incomplete"], area["timed_out"], area["paired_with_baseline"]),
                         (1, 1, 0))
        self.assertEqual(area["net_sheets_saved_vs_baseline"], 0)
        self.assertTrue(all(row.stable and not row.fallback_used for row in rows))
        self.assertEqual(rows[0].strategy, ROW_BY_ROW)
