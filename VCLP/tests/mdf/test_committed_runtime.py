from pathlib import Path
import subprocess
import tempfile
import unittest

import mdfreader

from services.mdf.committed import Observation, write_committed

FIXTURE = Path(__file__).resolve().parents[2] / "build/host/vclp_runtime_capture_fixture"


class RuntimeToMdf(unittest.TestCase):
    @unittest.skipUnless(FIXTURE.is_file(), "build the pinned host runtime fixture first")
    def test_native_commits_survive_independent_mdf_readback(self):
        rows = []
        output = subprocess.check_output([str(FIXTURE)], text=True, timeout=15)
        for line in output.splitlines():
            boot, *fields = line.split(",")
            rows.append(Observation(bytes.fromhex(boot), *map(int, fields)))
        self.assertEqual(len(rows), 4)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runtime.mf4"
            write_committed(path, rows, {0: "Signal.Value0", 1: "Signal.Value1"})
            reader = mdfreader.Mdf(str(path))
            for slot in (0, 1):
                name = f"Signal.Value{slot}"
                values = reader.get_channel_data(name)
                self.assertEqual(values.dtype.kind, "u")
                self.assertEqual(values.dtype.itemsize, 4)
                self.assertEqual(values.tolist(), [43, 45])
                for suffix, expected in {
                    "Quality": [1, 1], "Type": [5, 5], "SourceNs": [101001, 101001],
                    "SourceSeq": [2, 4], "Epoch": [7, 7], "Node": [1, 1],
                    "Core": [0, 0], "Task": [9, 9], "Domain": [10, 10],
                    "Generation": [3, 3], "Release": [1, 4], "Commit": [1, 3],
                    "DispatchNs": [0, 1000], "CaptureDroppedBefore": [0, 1],
                    "Boot0": [0x1234560000000000] * 2, "Boot8": [0, 0],
                }.items():
                    self.assertEqual(reader.get_channel_data(f"{name}.{suffix}").tolist(), expected)
