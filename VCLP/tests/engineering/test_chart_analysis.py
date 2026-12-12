"""Adapted from ClusterManager tests/test_chart_analysis.py at f3cbf1a."""

from fractions import Fraction
from math import isclose
import unittest

from engineering.ui.chart_analysis import cursor_sample, range_statistics
from engineering.ui.time_window import Point, TimeWindow


class ChartAnalysisTest(unittest.TestCase):
    def test_statistics_raw_values_and_reverse_selection(self):
        points = [Point(1, 1), Point(2, 3), Point(3, None), Point(4, 5), Point(5, 99)]
        result = range_statistics({'a': iter(points)}, 4, 1)['a']
        self.assertEqual((result['count'], result['missing']), (3, 1))
        self.assertEqual((result['minimum'], result['maximum'], result['average'], result['span']), (1, 5, 3, 4))
        self.assertTrue(isclose(result['rms'], (35 / 3) ** .5))
        self.assertTrue(isclose(result['stddev'], (8 / 3) ** .5))
        self.assertEqual((result['first'], result['last']), (1, 4))

    def test_distinct_records_at_equal_timestamps_and_empty_series(self):
        result = range_statistics({'a': [Point(1, 10), Point(1, 0), Point(2, None)], 'b': []}, 0, 3)
        self.assertEqual((result['a']['count'], result['a']['average'], result['a']['missing']), (2, 5, 1))
        self.assertIsNone(result['b']['minimum'])
        self.assertEqual(result['b']['count'], 0)

    def test_cursor_preserves_explicit_and_temporal_gaps(self):
        points = [Point(20, 0), Point(10, 9), Point(12, None)]
        self.assertIsNone(cursor_sample(points, 9, 5))
        self.assertEqual(cursor_sample(points, 11, 5).value, 9)
        self.assertIsNone(cursor_sample(points, 12, 5).value)
        self.assertEqual(cursor_sample(points, 21, 5).value, 0)
        self.assertIsNone(cursor_sample(points, 26, 5))

    def test_full_resolution_stats_keep_narrow_peak_above_previous_limit(self):
        points = (Point(index, 100 if index == 1234 else 0) for index in range(100_000))
        result = range_statistics({'a': points}, 0, 100_000)['a']
        self.assertEqual((result['count'], result['maximum'], result['average']), (100_000, 100, Fraction(1, 1000)))

    def test_exact_large_integer_values_and_time_window(self):
        base = 2 ** 63
        result = range_statistics({'a': [Point(base, base), Point(base + 1, base + 1)]}, base, base + 1)['a']
        self.assertEqual(result['average'], Fraction(2 * base + 1, 2))
        self.assertEqual((result['stddev'], result['span']), (.5, 1))
        window = TimeWindow(base, base + 1)
        self.assertEqual(window.stamp(Fraction(1, 2)), Fraction(2 * base + 1, 2))
