import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CHECK = Path(__file__).resolve().parents[2] / "ci/check_policy.py"


class InfrastructureAcceptance(unittest.TestCase):
    def check_policy(self, root, components=()):
        (root / "third_party").mkdir(exist_ok=True)
        (root / "third_party/inventory.json").write_text(
            json.dumps({"schema_version": 1, "components": list(components)}), encoding="utf-8"
        )
        return subprocess.run(
            [sys.executable, str(CHECK), "--root", str(root)], capture_output=True, text=True
        )

    def test_inf_002_forbidden_core_firmware_include(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "core").mkdir()
            (root / "firmware").mkdir()
            (root / "firmware/driver.hpp").touch()
            source = root / "core/component.cpp"
            source.write_text('#include <cstdint>\n', encoding="utf-8")
            self.assertEqual(self.check_policy(root).returncode, 0)
            for include in ('"../firmware/driver.hpp"', '<firmware/driver.hpp>'):
                with self.subTest(include=include):
                    source.write_text(f"#include {include}\n", encoding="utf-8")
                    result = self.check_policy(root)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("forbidden core dependency", result.stdout)

    def test_inf_003_missing_library_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            component = {"name": "example", "source": "fixture", "scope": "test"}
            result = self.check_policy(root, [component])
            self.assertEqual(result.returncode, 1)
            self.assertIn("missing version", result.stdout)
            self.assertIn("missing license_spdx", result.stdout)
            component.update(version="1.0.0", license_spdx="MIT")
            self.assertEqual(self.check_policy(root, [component]).returncode, 0)
