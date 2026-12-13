"""Declared per-core CPU and reserved resource admission checks."""
import unittest

from core.admission.resources import RESOURCES, evaluate


class ResourceProfileTest(unittest.TestCase):
    def setUp(self):
        self.profile = {
            'capacity': dict.fromkeys(RESOURCES, 10),
            'mandatory_system': dict.fromkeys(RESOURCES, 3),
            'core_budget_ppm': {'app': 500_000},
        }
        self.demand = {
            'resources': dict.fromkeys(RESOURCES, 7),
            'tasks': [{'id': 'first', 'core': 'app', 'period_ns': 3, 'execution_budget_ns': 1},
                      {'id': 'second', 'core': 'app', 'period_ns': 6, 'execution_budget_ns': 1}],
        }

    def test_exact_capacity_and_utilization_are_admitted(self):
        report = evaluate(self.profile, self.demand)
        self.assertTrue(report['admitted'])
        self.assertEqual(report['cores']['app']['used_ppm_ceiling'], 500_000)
        self.assertEqual(report['physical_timing'], 'UNKNOWN')
        self.demand['tasks'][1]['period_ns'] = 5
        self.assertEqual(evaluate(self.profile, self.demand)['rejections'], ['CPU_BUDGET_EXCEEDED:app'])

    def test_invalid_or_incomplete_declarations_are_rejected(self):
        self.demand['resources']['journal_bytes'] = False
        with self.assertRaises(ValueError):
            evaluate(self.profile, self.demand)
        del self.demand['resources']['journal_bytes']
        with self.assertRaises(ValueError):
            evaluate(self.profile, self.demand)
