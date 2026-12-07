from pathlib import Path
import tempfile
import unittest

from stream_profile import run
from verify_stream import verify


class StreamProfile(unittest.TestCase):
    def test_multi_batch_writer_is_independently_readable(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "stream.mf4"
            result = run(path, 8, 100, 3,
                         batch_s=1, paced=False)
            self.assertEqual(result["outcome"], "pass")
            self.assertEqual(result["user_samples"], 2400)
            self.assertEqual(result["verified_channels"], [0, 7])
            full = verify(path, 8, 100, 3)
            self.assertEqual(full["checked_user_samples"], 2400)
            self.assertEqual(full["file_sha256"], result["file_sha256"])
