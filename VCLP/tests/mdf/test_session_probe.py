import json
from pathlib import Path
import tempfile
import unittest

import mdfreader

from services.mdf.session_probe import commit_probe_segment, scan_probe_session


class SessionCommitProbe(unittest.TestCase):
    def test_completed_and_interrupted_segments_are_distinguished(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            complete = commit_probe_segment(root, 0)
            self.assertEqual(len(mdfreader.Mdf(str(complete)).get_channel_data("Vehicle.Speed")), 3)
            interrupted = commit_probe_segment(root, 1, interrupt_after_segment=True)
            self.assertEqual(scan_probe_session(root)["complete"], [complete.name])
            self.assertEqual(scan_probe_session(root)["orphan"], [interrupted.name])
            self.assertEqual(len(mdfreader.Mdf(str(interrupted)).get_channel_data("Vehicle.Speed")), 3)
            (root / "segment_000002.open.mf4").write_bytes(b"unfinished")
            self.assertEqual(scan_probe_session(root)["open"], ["segment_000002.open.mf4"])
            self.assertEqual(scan_probe_session(root)["orphan"], [interrupted.name])

    def test_manifest_checksum_and_missing_segment_are_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            segment = commit_probe_segment(root, 0)
            with segment.open("ab") as stream:
                stream.write(b"corrupt")
            self.assertEqual(scan_probe_session(root)["checksum_mismatch"], [segment.name])
            segment.unlink()
            self.assertEqual(scan_probe_session(root)["missing"], [segment.name])
            manifest = root / "manifest.json"
            data = json.loads(manifest.read_text())
            data["segments"].append(data["segments"][0])
            manifest.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "duplicate"):
                scan_probe_session(root)

    def test_invalid_commit_metadata_and_symlink_are_never_complete(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            segment = commit_probe_segment(root, 0)
            manifest = root / "manifest.json"
            original = json.loads(manifest.read_text())
            for change in ({"status": "OPEN"}, {"sha256": "bad"},
                           {"name": "../segment_000000.mf4"}):
                modified = json.loads(json.dumps(original))
                modified["segments"][0].update(change)
                manifest.write_text(json.dumps(modified))
                with self.assertRaises(ValueError):
                    scan_probe_session(root)
            manifest.write_text(json.dumps(original))
            outside = root.parent / (root.name + ".mf4")
            segment.rename(outside)
            try:
                segment.symlink_to(outside)
                scan = scan_probe_session(root)
                self.assertEqual(scan["complete"], [])
                self.assertEqual(scan["checksum_mismatch"], [segment.name])
            finally:
                outside.unlink(missing_ok=True)
