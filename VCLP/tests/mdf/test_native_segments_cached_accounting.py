"""Bounded cached accounting for already finalized NativeSegments."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from services.mdf.native_segments import NativeSegments


class NativeSegmentsCachedAccountingTest(unittest.TestCase):
    def test_committed_bytes_advance_only_after_manifest_commit(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            segments = NativeSegments(root)
            self.assertEqual(segments.committed_bytes, 0)
            first = root / "ready-0.mf4"
            first.write_bytes(b"first-segment")
            self.assertTrue(segments.publish(0, first))
            expected = (root / "segment_000000.mf4").stat().st_size
            self.assertEqual(segments.committed_bytes, expected)
            self.assertFalse(segments.publish(0, first))
            self.assertEqual(segments.committed_bytes, expected)

            second = root / "ready-1.mf4"
            second.write_bytes(b"second-segment-bytes")
            self.assertTrue(segments.publish(1, second))
            self.assertEqual(segments.committed_bytes,
                             expected + (root / "segment_000001.mf4").stat().st_size)

    def test_committed_metadata_and_sequence_survive_reopen(self):
        import json

        with TemporaryDirectory() as folder:
            root = Path(folder)
            segments = NativeSegments(root, stream_id="user-group:2")
            first = root / "ready-0.mf4"
            first.write_bytes(b"first")
            (root / "ready-0.mf4.metadata.json").write_text(json.dumps({
                "record_count": 4, "capture_min_ns": 10, "capture_max_ns": 40,
                "source_min_ns": 8, "source_max_ns": 35}))
            self.assertTrue(segments.publish(0, first, dependencies=("dataset:a",)))
            manifest = json.loads((root / "manifest.json").read_bytes())
            entry = manifest["segments"][0]
            self.assertEqual((entry["sequence"], entry["stream_id"], entry["record_count"]),
                             (0, "user-group:2", 4))
            self.assertEqual((entry["capture_min_ns"], entry["capture_max_ns"]), (10, 40))
            self.assertEqual(entry["dependencies"], ["dataset:a"])
            self.assertFalse((root / "ready-0.mf4.metadata.json").exists())

            restored = NativeSegments(root, stream_id="user-group:2")
            self.assertEqual(restored.next_sequence, 1)
            second = root / "ready-1.mf4"
            second.write_bytes(b"second")
            self.assertTrue(restored.publish(1, second))
            manifest = json.loads((root / "manifest.json").read_bytes())
            self.assertEqual([row["sequence"] for row in manifest["segments"]], [0, 1])
            self.assertEqual(manifest["next_sequence"], 2)

    def test_invalid_time_metadata_is_rejected_before_commit(self):
        import json

        with TemporaryDirectory() as folder:
            root = Path(folder)
            segments = NativeSegments(root)
            ready = root / "ready.mf4"
            ready.write_bytes(b"sample")
            (root / "ready.mf4.metadata.json").write_text(json.dumps({
                "record_count": 1, "capture_min_ns": 9, "capture_max_ns": 8}))
            with self.assertRaisesRegex(ValueError, "time range"):
                segments.publish(0, ready)
            self.assertTrue(ready.is_file())
            self.assertFalse((root / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
