from pathlib import Path
import tempfile
import subprocess
import sys
import unittest

from stream_profile import run
from verify_stream import verify
from services.mdf.session_probe import commit_segment, scan_probe_session


class StreamProfile(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("linux"), "SIGKILL host fault injection")
    def test_sigkill_queued_writer_after_segment_rename(self):
        with tempfile.TemporaryDirectory() as directory:
            script = """
import os
from pathlib import Path
import signal
import sys
sys.path.insert(0, str(Path.cwd() / 'tests/mdf'))
from stream_profile import run
from services.mdf.session_probe import commit_segment
root = Path(sys.argv[1])
def write(path):
    run(path, 4, 50, 2, paced=False, can_frames_per_bus_s=25)
def stage(name):
    if name == 'after_segment_rename':
        os.kill(os.getpid(), signal.SIGKILL)
commit_segment(root, 0, write, stage_hook=stage)
"""
            process = subprocess.run([sys.executable, "-c", script, directory],
                                     capture_output=True, text=True)
            self.assertEqual(process.returncode, -9, process.stderr)
            root = Path(directory)
            scan = scan_probe_session(root)
            self.assertEqual(scan["complete"], [])
            self.assertEqual(scan["orphan"], ["segment_000000.mf4"])
            self.assertEqual(verify(root / scan["orphan"][0], 4, 50, 2, 25)["outcome"],
                             "pass")

    def test_queued_writer_segment_commit_and_orphan_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            def write(path):
                run(path, 4, 50, 2, paced=False, can_frames_per_bus_s=25)
            completed = commit_segment(root, 0, write)
            interrupted = commit_segment(root, 1, write, interrupt_after_segment=True)
            scan = scan_probe_session(root)
            self.assertEqual(scan["complete"], [completed.name])
            self.assertEqual(scan["orphan"], [interrupted.name])
            self.assertEqual(scan["open"], [])
            self.assertEqual(verify(completed, 4, 50, 2, 25)["outcome"], "pass")
            self.assertEqual(verify(interrupted, 4, 50, 2, 25)["outcome"], "pass")

    def test_four_bus_logging_profile_is_independently_readable(self):
        import mdfreader
        import numpy as np
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "four-bus.mf4"
            result = run(path, 8, 100, 2, paced=False, can_frames_per_bus_s=250)
            self.assertEqual(result["raw_can_frames"], 2000)
            reader = mdfreader.Mdf(str(path), channel_list=[
                "CAN_DataFrame.BusChannel", "CAN_DataFrame.SourceNs", "CAN_DataFrame.ID",
                "CAN_DataFrame.DataLength", "CAN_DataFrame.DataBytes",
            ])
            buses = reader.get_channel_data("CAN_DataFrame.BusChannel")
            self.assertEqual([int(np.count_nonzero(buses == bus)) for bus in range(4)],
                             [500] * 4)
            self.assertTrue(np.all(reader.get_channel_data("CAN_DataFrame.DataLength") == 8))
            source_ns = reader.get_channel_data("CAN_DataFrame.SourceNs")
            self.assertEqual(len(source_ns), 2000)
            self.assertEqual(source_ns[0], 0)
            self.assertEqual(source_ns[4], 4_000_000)
            self.assertEqual(source_ns[1000], 1_000_000_000)
            self.assertEqual(reader.get_channel_data("CAN_DataFrame.ID")[0], 0x200)
            self.assertTrue(np.array_equal(
                np.frombuffer(bytes(reader.get_channel_data("CAN_DataFrame.DataBytes")[0]),
                              dtype=np.uint8)[:8],
                np.arange(8, dtype=np.uint8)))
            checked = verify(path, 8, 100, 2, can_frames_per_bus_s=250)
            self.assertEqual(checked["checked_raw_can_frames"], 2000)

    def test_multi_batch_writer_is_independently_readable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stream.mf4"
            result = run(path, 8, 100, 3,
                         batch_s=1, paced=True)
            self.assertEqual(result["outcome"], "pass")
            self.assertEqual(result["user_samples"], 2400)
            self.assertEqual(result["verified_channels"], [0, 7])
            full = verify(path, 8, 100, 3)
            self.assertEqual(full["checked_user_samples"], 2400)
            self.assertEqual(full["file_sha256"], result["file_sha256"])

    def test_bounded_queue_rejects_writer_stall_without_silent_loss(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(RuntimeError, "capture queue full"):
                run(Path(directory) / "stalled.mf4", 2, 10, 8,
                    batch_s=1, paced=False, writer_delay_s=0.1)

    def test_cli_writes_failure_evidence_for_full_queue(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "stalled.mf4"
            script = Path(__file__).with_name("stream_profile.py")
            process = subprocess.run([
                sys.executable, str(script), "--channels", "2", "--rate-hz", "10",
                "--duration-s", "8", "--unpaced", "--writer-delay-ms", "100",
                "--output", str(target),
            ], capture_output=True, text=True)
            self.assertEqual(process.returncode, 1)
            self.assertIn("capture queue full", process.stderr)
            import json
            report = json.loads(target.with_suffix(".json").read_text())
            self.assertEqual(report["outcome"], "fail")
            self.assertIn("capture queue full", report["error"])
            self.assertEqual(report["capture_queue_capacity"], 2)
            self.assertGreaterEqual(report["capture_queue_drops"], 1)
