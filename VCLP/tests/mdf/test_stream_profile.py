from pathlib import Path
import tempfile
import subprocess
import sys
import unittest

from stream_profile import run
from verify_stream import verify


class StreamProfile(unittest.TestCase):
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
