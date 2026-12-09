from pathlib import Path
import tempfile
import unittest

import mdfreader

from services.mdf.committed import Observation, write_committed
from simulation.virtual_ecu.runtime_replay import run_capture

FIXTURE = Path(__file__).resolve().parents[2] / "build/host/vclp_virtual_runtime"


class VirtualRuntimeMdf(unittest.TestCase):
    @unittest.skipUnless(FIXTURE.is_file(), "build the pinned host runtime fixture first")
    def test_decoded_frames_drive_native_output_and_terminal_loss_is_readable(self):
        before, after = run_capture(FIXTURE)
        self.assertNotEqual(before.boot, after.boot)
        self.assertEqual(before.outcomes, (0, 3, 0, 0))
        self.assertEqual(after.outcomes, (0, 0))
        self.assertEqual([before.terminal_loss, after.terminal_loss], [0, 1])
        with tempfile.TemporaryDirectory() as directory:
            for index, (replay, expected) in enumerate(((before, [285., -855.]), (after, [5.]))):
                observations = []
                for line in replay.rows:
                    boot, *fields = line.split(",")
                    observations.append(Observation(bytes.fromhex(boot), *map(int, fields)))
                path = Path(directory) / f"boot-{index}.mf4"
                write_committed(path, observations, {1: "Derived"}, raw_frames=replay.raw,
                                terminal_loss=replay.terminal_loss, session_end_ns=replay.raw[-1].rx_ns)
                reader = mdfreader.Mdf(str(path))
                self.assertEqual(reader.get_channel_data("Derived").tolist(), expected)
                def contents(name):
                    return reader.get_channel_data(name).tolist()
                self.assertEqual(contents("CAN_DataFrame.BusChannel"),
                                 [0, 0, 1, 1] if index == 0 else [0, 1])
                self.assertEqual(contents("CAN_DataFrame.EDL"), [1] * len(replay.raw))
                self.assertEqual(contents("CAN_DataFrame.BRS"), [1] * len(replay.raw))
                self.assertEqual(contents("CAN_DataFrame.ReceiveNs"), [r.rx_ns for r in replay.raw])
                self.assertEqual([bytes(p)[:8] for p in reader.get_channel_data("CAN_DataFrame.DataBytes")],
                                 [r.payload for r in replay.raw])
                self.assertEqual(contents("Derived.Boot0"),
                                 [int(replay.boot[:16], 16)] * len(expected))
                if index == 0:
                    self.assertEqual(contents("Derived.SourceNs"), [100_000, 600_000])
                    self.assertEqual(contents("Derived.Quality"), [1, 13])
                    self.assertEqual(contents("Derived.Release"), [1, 3])
                    self.assertNotIn("Capture.TerminalRejectedBlocks", reader)
                else:
                    self.assertEqual(contents("Capture.TerminalRejectedBlocks"), [1])
