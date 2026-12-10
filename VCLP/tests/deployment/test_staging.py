from hashlib import sha256
from pathlib import Path
import tempfile
import unittest

from services.deployment.staging import ComponentStaging


class DeploymentStaging(unittest.TestCase):
    def test_interrupted_upload_resumes_and_inactive_until_hash_verified(self):
        data = b"good image component"
        digest = sha256(data).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "staging"
            stage = ComponentStaging(root, {digest: len(data)})
            self.assertEqual(stage.upload_chunk(digest, 0, data[:4]), 4)
            self.assertFalse((root / digest).exists())
            self.assertEqual(stage.status(digest), {"state": "STAGED", "received": 4,
                                                   "expected": len(data)})
            stage = ComponentStaging(root, {digest: len(data)})
            with self.assertRaisesRegex(ValueError, "incomplete"):
                stage.verify_component(digest)
            self.assertEqual(stage.upload_chunk(digest, 0, data[:4]), 4)
            with self.assertRaisesRegex(ValueError, "gap"):
                stage.upload_chunk(digest, 5, b"x")
            stage.upload_chunk(digest, 4, data[4:])
            self.assertEqual(stage.verify_component(digest).read_bytes(), data)
            self.assertEqual(stage.status(digest)["state"], "VERIFIED")
            self.assertEqual(stage.upload_chunk(digest, 0, data[:4]), len(data))

    def test_unadmitted_paths_and_hash_mismatch_cannot_publish(self):
        digest = sha256(b"data").hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "staging"
            stage = ComponentStaging(root, {digest: 4})
            outside = root.parent / "image"
            outside.write_bytes(b"previous good")
            for path in (str(outside), "../image", "archive/../../image"):
                with self.assertRaises(ValueError):
                    stage.upload_chunk(path, 0, b"bad")
            self.assertEqual(list(root.iterdir()), [])
            self.assertEqual(outside.read_bytes(), b"previous good")
            stage.upload_chunk(digest, 0, b"oops")
            with self.assertRaisesRegex(ValueError, "hash mismatch"):
                stage.verify_component(digest)
            self.assertEqual(list(root.iterdir()), [])
            stage.upload_chunk(digest, 0, b"data")
            self.assertEqual(stage.verify_component(digest).read_bytes(), b"data")
