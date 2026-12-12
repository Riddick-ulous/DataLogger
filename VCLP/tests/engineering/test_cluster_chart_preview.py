"""Tests for the VCLP adapter. Source tests are run at their pinned checkout."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from engineering.ui.cluster_chart_preview import ChartPreview


class ReuseGate(unittest.TestCase):
    def test_refuses_unpinned_source(self):
        with TemporaryDirectory() as temporary:
            checkout = Path(temporary)
            (checkout / "cluster_manager").mkdir()
            (checkout / "cluster_manager" / "time_window.py").write_text("raise AssertionError()\n")
            with self.assertRaisesRegex(ValueError, "does not match ClusterManager"):
                ChartPreview(checkout)

    @unittest.skipUnless(os.environ.get("VCLP_CLUSTER_CHART_SOURCE"), "pinned source checkout required")
    def test_exact_original_statistics_preserve_zero_peak_and_invalidity(self):
        checkout = os.environ["VCLP_CLUSTER_CHART_SOURCE"]
        samples = [(float(index), 100 if index == 1234 else None if index == 1000 else 0)
                   for index in range(6000)]
        result = ChartPreview(checkout).analyse("A", samples, 0, 6000)
        self.assertEqual((result["count"], result["missing"]), (5999, 1))
        self.assertEqual((result["minimum"], result["maximum"]), (0, 100))
        self.assertAlmostEqual(result["average"], 100 / 5999)
        with self.assertRaisesRegex(ValueError, "unique timestamps"):
            ChartPreview(checkout).analyse("A", [(1.0, 0), (1.0, 10)], 0, 2)
