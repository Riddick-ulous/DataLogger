from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


class OfflineDisplayTest(unittest.TestCase):
    def test_decimation_preserves_extrema_and_bounds_without_changing_file(self):
        import numpy as np
        from asammdf import MDF, Signal
        from engineering.sysinspect.offline import channels, display_series, range_samples

        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "samples.mf4"
            samples = np.array([3., 1., 9., 7., 8., 4.])
            with MDF() as file:
                file.append([Signal(samples=samples, timestamps=np.arange(6.0), name="A", unit="V",
                                    invalidation_bits=np.array([0, 0, 0, 1, 0, 0], dtype=bool))])
                file.save(path)
            channel, = channels(path)
            unit, points = display_series(path, channel, 1., 5., buckets=2)
            self.assertEqual(unit, "V")
            self.assertEqual([(t, y) for t, y in points if np.isfinite(y)],
                             [(1., 1.), (2., 9.), (4., 8.), (5., 4.)])
            self.assertTrue(any(np.isnan(value) for _, value in points))
            observed = list(range_samples(path, channel, 1., 5.))
            self.assertEqual([(point.stamp, point.value, point.record) for point in observed],
                             [(1., 1., 1), (2., 9., 2), (3., None, 3), (4., 8., 4), (5., 4., 5)])
            with MDF(path) as file:
                self.assertEqual(file.get("A", ignore_invalidation_bits=True).samples.tolist(), samples.tolist())

    def test_exact_integer_master_and_repeated_uint64_observations(self):
        import numpy as np
        from asammdf import MDF, Signal
        from engineering.sysinspect.offline import analyse_range, channels, inspect_cursor, range_samples
        from engineering.ui.time_window import TimeWindow

        with TemporaryDirectory() as temporary:
            path = Path(temporary) / 'exact.mf4'
            large = 2 ** 63
            stamps = np.array([large, large, large + 1], dtype=np.uint64)
            values = np.array([large, large + 1, large + 2], dtype=np.uint64)
            with MDF(version='4.20') as file:
                file.append([Signal(values, stamps, name='A')])
                file.save(path)
            channel, = channels(path)
            points = list(range_samples(path, channel, large, large + 1))
            self.assertEqual([(point.stamp, point.value, point.record) for point in points],
                             [(large, large, 0), (large, large + 1, 1), (large + 1, large + 2, 2)])
            window = TimeWindow(large, large + 1)
            self.assertEqual(analyse_range(path, [channel], window)[channel]['average'], large + 1)
            self.assertEqual(inspect_cursor(path, [channel], window, large)[channel].record, 1)
