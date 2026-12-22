from pathlib import Path
from hashlib import sha256
import os
import struct
import subprocess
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
        self.assertEqual(after.outcomes, (4, 0, 0))
        self.assertEqual([before.terminal_loss, after.terminal_loss], [0, 1])
        with tempfile.TemporaryDirectory() as directory:
            for index, (replay, expected) in enumerate(((before, [285., -855.]), (after, [5.]))):
                observations = []
                for line in replay.rows:
                    observations.append(Observation.from_native_line(line))
                path = Path(directory) / f"boot-{index}.mf4"
                write_committed(path, observations, {1: "Derived"}, raw_frames=replay.raw,
                                terminal_loss=replay.terminal_loss, session_end_ns=replay.raw[-1].rx_ns)
                reader = mdfreader.Mdf(str(path))
                self.assertEqual(reader.get_channel_data("Derived").tolist(), expected)
                def contents(name):
                    return reader.get_channel_data(name).tolist()
                self.assertEqual(contents("CAN_DataFrame.BusChannel"),
                                 [0, 0, 1, 1] if index == 0 else [0, 0, 1])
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
                    self.assertEqual(contents("CAN_DataFrame.BootHigh"),
                                     [int(before.boot[:16], 16)] + [int(after.boot[:16], 16)] * 2)

    @unittest.skipUnless(FIXTURE.is_file(), "build the pinned host runtime fixture first")
    def test_empty_user_selection_retains_core_and_real_capture_loss(self):
        from struct import unpack_from
        from uuid import UUID
        from core.diagnostics.core_samples import core_samples
        from core.diagnostics.events import CoreEvent

        replay = run_capture(FIXTURE)[-1]
        end_ns = replay.raw[-1].rx_ns
        samples = core_samples({"System.Logging.Dropped": (replay.terminal_loss, end_ns)}, end_ns)
        self.assertEqual(len(samples), 76)
        event = CoreEvent(1, 19, 9, 3, 0, end_ns, 1, UUID(replay.boot), 10,
                          1, 255, 1, end_ns, UUID(int=0), bytes(32),
                          replay.terminal_loss, 1, UUID("6de93966-9f1d-43e8-a830-f81197ffdb53"))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mandatory-only.mf4"
            write_committed(path, (), {}, core=samples, core_events=((end_ns, event),),
                            session_end_ns=end_ns)
            reader = mdfreader.Mdf(str(path))
            for sample in samples:
                self.assertIn(sample.name, reader)
                actual_quality = reader.get_channel_data(sample.name + ".Quality").tolist()
                self.assertEqual(actual_quality, [int(sample.name == "System.Logging.Dropped")])
            self.assertEqual(reader.get_channel_data("System.Logging.Dropped").tolist(), [1])
            payloads = reader.get_channel_data("System.Event.RecordV1")
            encoded = bytes(payloads[0])
            self.assertEqual(len(encoded), 144)
            self.assertEqual(unpack_from("<H", encoded, 2), (19,))
            self.assertEqual(unpack_from("<QQ", encoded, 112), (1, 1))
            self.assertEqual(encoded[32:48], bytes.fromhex(replay.boot))

    @unittest.skipUnless(FIXTURE.is_file(), "build the pinned host runtime fixture first")
    def test_profile_a_capture_writes_each_native_commit_in_release_order(self):
        """The coherent Capture record is emitted at the native commit boundary."""
        with tempfile.TemporaryDirectory() as directory:
            fifo = Path(directory) / "capture.fifo"
            os.mkfifo(fifo, 0o600)
            reader = os.open(fifo, os.O_RDONLY | os.O_NONBLOCK)
            boot = "01" + "00" * 15
            dataset = Path(__file__).resolve().parents[2] / "build/host/generated_virtual_bindings.dataset.json"
            revision = sha256(dataset.read_bytes()).hexdigest()
            commands = [
                boot,
                f"12 0 {os.fsencode(fifo).hex()} 0 65536 1 0 4 1 1",
                f"15 0 {revision}",
                f"1 0 1 0 100000 100000 1 {boot} 0234f2a000000000",
                f"1 0 2 0 200000 200000 1 {boot} 0204000000000000",
                f"1 0 3 0 300000 300000 1 {boot} 0208000000000000",
                "14 0",
                "3",
            ]
            try:
                result = subprocess.run([str(FIXTURE)], input="\n".join(commands) + "\n",
                                        text=True, capture_output=True, check=True, timeout=10)
                self.assertIn("record 1", result.stdout)
                self.assertIn("record 3 0", result.stdout)
                data = bytearray()
                while True:
                    try:
                        chunk = os.read(reader, 1024 * 1024)
                    except BlockingIOError:
                        break
                    if not chunk:
                        break
                    data.extend(chunk)
                self.assertEqual(len(data), 3 * 70)
                rows = [data[offset:offset + 70] for offset in range(0, len(data), 70)]
                self.assertEqual([struct.unpack_from("<Q", row, 8)[0] for row in rows],
                                 [100_000, 200_000, 300_000])
                self.assertEqual([struct.unpack_from("<Q", row, 32)[0] for row in rows], [1, 2, 3])
                self.assertEqual([struct.unpack_from("<d", row, 60)[0] for row in rows], [285., 5., 7.])
                self.assertEqual([row[68] for row in rows], [1, 1, 1])
            finally:
                os.close(reader)
