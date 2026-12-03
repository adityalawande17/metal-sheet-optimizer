from importlib.util import find_spec
import unittest


@unittest.skipUnless(find_spec("sklearn"), "scikit-learn is required for selector tests")
class SelectorEvaluationTests(unittest.TestCase):
    def test_timed_out_layout_cannot_win_on_sheets(self):
        from benchmarks.evaluate_selector import compare

        score = compare([
            {"fixed_status": "complete", "tree_status": "timeout", "fixed_sheets": 3,
             "tree_sheets": 1},
            {"fixed_status": "complete", "tree_status": "complete", "fixed_sheets": 3,
             "tree_sheets": 2},
        ])
        self.assertEqual(score["fixed_only_complete"], 1)
        self.assertEqual(score["completed_by_both"], 1)
        self.assertEqual(score["net_sheets_saved"], 1)

    def test_budget_includes_strategy_selection(self):
        from benchmarks.evaluate_selector import fixed_strategy, run_policy
        from benchmarks.jobs import suite

        result = run_policy(suite("development")[0], fixed_strategy, budget=0)
        self.assertEqual(result.status, "timeout")
        self.assertEqual(result.sheets, 0)

    def test_single_family_improvement_keeps_fixed_default(self):
        from benchmarks.evaluate_selector import recommendation
        from benchmarks.selector import FIXED_STRATEGY

        improved = {"tree_only_complete": 0, "net_sheets_saved": 1}
        tied = {"tree_only_complete": 0, "net_sheets_saved": 0}
        overall = {"fixed_only_complete": 0}
        self.assertEqual(recommendation(overall, {"a": improved, "b": tied}, True), FIXED_STRATEGY)
        self.assertEqual(recommendation(overall, {"a": improved, "b": improved}, True),
                         "Decision tree")
