from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from core.app_state.checkpoint import StateCheckpoint


class AppStateTest(unittest.TestCase):
    def test_interrupted_staging_and_previous_good(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            owner = StateCheckpoint(root, schema_digest="a" * 64, region_bytes=4)
            owner.commit(owner.stage(b"pre!"))
            owner.commit(owner.stage(b"good"))
            staged = owner.stage(b"late")
            reopened = StateCheckpoint(root, schema_digest="a" * 64, region_bytes=4)
            self.assertEqual(reopened.restore(), b"good")
            self.assertEqual(reopened.restore(previous_good=True), b"pre!")
            with self.assertRaisesRegex(ValueError, "region size"):
                reopened.stage(b"large")
            other = StateCheckpoint(root, schema_digest="b" * 64, region_bytes=4)
            with self.assertRaisesRegex(ValueError, "schema"):
                other.restore()
            with self.assertRaisesRegex(ValueError, "staged application state schema"):
                other.commit(staged)
