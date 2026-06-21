from __future__ import annotations

import sys
import unittest
from pathlib import Path

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
if str(RUNTIME_ROOT) not in sys.path:
    sys.path.insert(0, str(RUNTIME_ROOT))

from network_receiver import inbox_temp_path, normalize_remote_filename


class NetworkReceiverPathTests(unittest.TestCase):
    def test_remote_filename_allows_safe_relative_subdirectories(self) -> None:
        remote_path, display = normalize_remote_filename("dbc/example.dbc")

        self.assertEqual(remote_path, Path("dbc") / "example.dbc")
        self.assertEqual(display, "dbc/example.dbc")
        self.assertEqual(inbox_temp_path(Path("inbox"), remote_path), Path("inbox") / "incoming_dbc__example.dbc")

    def test_remote_filename_rejects_path_traversal_and_absolute_paths(self) -> None:
        for unsafe in ("../config.toml", "dbc/../../config.toml", "/tmp/config.toml", "C:/tmp/config.toml"):
            with self.subTest(unsafe=unsafe):
                with self.assertRaises(ValueError):
                    normalize_remote_filename(unsafe)


if __name__ == "__main__":
    unittest.main()
