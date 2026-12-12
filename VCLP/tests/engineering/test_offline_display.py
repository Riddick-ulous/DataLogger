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
            self.assertEqual(list(range_samples(path, channel, 1., 5.)),
                             [(1., 1.), (2., 9.), (3., None), (4., 8.), (5., 4.)])
            with self.assertRaisesRegex(ValueError, "exceeds sample budget"):
                list(range_samples(path, channel, 1., 5., limit=4))
            with MDF(path) as file:
                self.assertEqual(file.get("A", ignore_invalidation_bits=True).samples.tolist(), samples.tolist())
