import unittest

from benchmarks.jobs import suite
from src.optimizer import AREA_FIT, SHORT_SIDE_FIT, run_strategy


class BenchmarkJobTests(unittest.TestCase):
    def test_family_split_and_seed_replay(self):
        development = suite("development")
        holdout = suite("holdout")
        self.assertEqual((len(development), len(holdout)), (80, 40))
        self.assertEqual(development, suite("development"))
        self.assertNotEqual(development, suite("development", seed=1))
        self.assertFalse({j.family for j in development} & {j.family for j in holdout})
        self.assertEqual(len({j.job_id for j in development + holdout}), 120)

    def test_each_strategy_has_its_own_search_budget(self):
        job = suite("development")[0]
        for strategy in (SHORT_SIDE_FIT, AREA_FIT):
            with self.subTest(strategy=strategy):
                candidate, timed_out = run_strategy(job.parts, job.stock, strategy, time_limit=0)
                self.assertTrue(timed_out)
                self.assertEqual(len(candidate.validation.missing), len(job.parts))
                self.assertFalse(candidate.validation.errors)
