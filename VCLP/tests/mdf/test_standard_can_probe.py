from pathlib import Path
import tempfile
import unittest

import asammdf
from asammdf.blocks import v4_constants
import mdfreader
import numpy as np

from services.mdf.standard_can_probe import write_standard_can_probe


class StandardCanProbe(unittest.TestCase):
    def test_bus_event_metadata_and_independent_payload_reader(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "can.mf4"
            write_standard_can_probe(path)
            with asammdf.MDF(path) as mdf:
                group = mdf.groups[0].channel_group
                self.assertTrue(group.flags & v4_constants.FLAG_CG_BUS_EVENT)
                self.assertTrue(group.flags & v4_constants.FLAG_CG_PLAIN_BUS_EVENT)
                self.assertEqual(group.acq_source.bus_type, v4_constants.BUS_TYPE_CAN)
                self.assertEqual(set(mdf.bus_logging_map["CAN"][1]),
                                 {0x123, 0x456, 0x1ABCDE})
            reader = mdfreader.Mdf(str(path))
            prefix = "CAN_DataFrame."
            for name in ("ID", "IDE", "DLC", "DataLength", "DataBytes",
                         "BusChannel", "SourceNs"):
                self.assertIn(prefix + name, reader)
            np.testing.assert_array_equal(reader.get_channel_data(prefix + "ID"),
                                          [0x123, 0x456, 0x1ABCDE])
            np.testing.assert_array_equal(reader.get_channel_data(prefix + "DataLength"),
                                          [0, 8, 64])
            np.testing.assert_array_equal(reader.get_channel_data(prefix + "DLC"),
                                          [0, 8, 15])
            np.testing.assert_array_equal(reader.get_channel_data(prefix + "IDE"), [0, 0, 1])
            np.testing.assert_array_equal(reader.get_channel_data(prefix + "BusChannel"),
                                          [1, 1, 1])
            np.testing.assert_array_equal(reader.get_channel_data(prefix + "SourceNs"),
                                          [0, 100_000_000, 200_000_000])
            payload = reader.get_channel_data(prefix + "DataBytes")
            np.testing.assert_array_equal(np.frombuffer(bytes(payload[0]), dtype=np.uint8),
                                          np.zeros(64, dtype=np.uint8))
            np.testing.assert_array_equal(np.frombuffer(bytes(payload[1]), dtype=np.uint8)[:8],
                                          np.arange(8, dtype=np.uint8))
            np.testing.assert_array_equal(np.frombuffer(bytes(payload[2]), dtype=np.uint8),
                                          np.arange(64, dtype=np.uint8))
            np.testing.assert_allclose(reader.get_channel_data(reader.get_channel_master(prefix + "ID")),
                                       [0, 0.1, 0.2], rtol=0, atol=1e-12)
