from dataclasses import replace
from importlib.util import find_spec
import unittest


@unittest.skipUnless(find_spec("sklearn"), "scikit-learn is required for selector tests")
class SelectorTests(unittest.TestCase):
    def test_labels_prioritize_completion_then_sheets_then_fixed_strategy(self):
        from benchmarks.jobs import suite
        from benchmarks.run import measure
        from benchmarks.selector import CHOICES, FIXED_STRATEGY, development_examples

        job = suite("development")[0]
        fixed, alternative = CHOICES
        rows = [measure(job, method, 0.25, 1) for method in CHOICES]
        tied = [replace(row, status="complete", sheets=3) for row in rows]
        self.assertEqual(development_examples([job], tied)[0].label, FIXED_STRATEGY)
        self.assertEqual(development_examples([job], [tied[0], replace(tied[1], sheets=2)])[0].label,
                         alternative)
        fallback = [tied[0], replace(tied[1], status="incomplete", sheets=1)]
        self.assertEqual(development_examples([job], fallback)[0].label, fixed)
        incomplete = [replace(row, status="incomplete") for row in tied]
        self.assertIsNone(development_examples([job], incomplete)[0].label)

    def test_feature_vector_uses_order_and_stock_only(self):
        from benchmarks.jobs import suite
        from benchmarks.selector import FEATURE_NAMES, order_features

        job = suite("development")[0]
        features = order_features(job.parts, job.stock)
        self.assertEqual(len(features), len(FEATURE_NAMES))
        self.assertEqual(features[0], len(job.parts))
        self.assertEqual(features, order_features(list(reversed(job.parts)), job.stock))
        larger_stock = replace(job.stock, available_sheets=job.stock.available_sheets + 1)
        index = FEATURE_NAMES.index("stock_area_pressure")
        self.assertLess(order_features(job.parts, larger_stock)[index], features[index])
