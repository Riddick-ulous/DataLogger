"""Independent-reader check of the bounded MDF library probe."""

from pathlib import Path
import tempfile
import unittest

import mdfreader
import numpy as np

from services.mdf.poc import write_probe


class MdfInteropProbe(unittest.TestCase):
    def test_independent_reader_checks_values_quality_and_time(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "probe.mf4"
            write_probe(path)
            self.assertEqual(path.read_bytes()[:8], b"MDF     ")
            recording = mdfreader.Mdf(str(path))
            np.testing.assert_array_equal(recording.get_channel_data("Vehicle.Speed"), [10, 11, 12])
            np.testing.assert_array_equal(recording.get_channel_data("Vehicle.Speed.quality"), [1, 1, 3])
            np.testing.assert_array_equal(recording.get_channel_data("Vehicle.Speed.source_ns"),
                                          [0, 1_000_000_000, 2_000_000_000])
            np.testing.assert_array_equal(recording.get_channel_data("Dynamics.Counter"),
                                          np.arange(2_000))
            np.testing.assert_array_equal(recording.get_channel_data("Dynamics.Counter.source_ns"),
                                          np.arange(2_000, dtype=np.uint64) * 500_000)
