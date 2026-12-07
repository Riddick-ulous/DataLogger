from pathlib import Path
import tempfile
import unittest

from stream_profile import run


class StreamProfile(unittest.TestCase):
    def test_multi_batch_writer_is_independently_readable(self):
        with tempfile.TemporaryDirectory() as directory:
            result = run(Path(directory) / "stream.mf4", 8, 100, 3,
                         batch_s=1, paced=False)
            self.assertEqual(result["outcome"], "pass")
            self.assertEqual(result["user_samples"], 2400)
            self.assertEqual(result["verified_channels"], [0, 7])
