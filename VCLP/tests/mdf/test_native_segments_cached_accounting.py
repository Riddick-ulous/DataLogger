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


if __name__ == "__main__":
    unittest.main()
