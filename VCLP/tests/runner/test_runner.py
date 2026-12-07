import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

RUNNER = Path(__file__).with_name("run.py")


class RunnerAcceptance(unittest.TestCase):
    def run_cases(self, work, cases, destination):
        manifest = work / "manifest.json"
        manifest.write_text(json.dumps({"schema_version": 1, "cases": cases}), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(RUNNER), str(manifest), "--out", str(work / destination), "--seed", "42"],
            capture_output=True, text=True,
        )
        self.assertTrue((work / destination / "report.json").exists(), result.stderr)
        return result.returncode, json.loads((work / destination / "report.json").read_text())

    def test_run_001_distinguishes_all_outcomes(self):
        cases = [
            {"id": "pass", "target": "host", "command": [sys.executable, "-c", "print('ok')"]},
            {"id": "fail", "target": "sil", "command": [sys.executable, "-c", "raise SystemExit(7)"]},
            {"id": "skip", "target": "host", "command": ["unused"], "skip_reason": "fixture omitted"},
            {"id": "blocked", "target": "hil", "command": ["unused"]},
        ]
        with tempfile.TemporaryDirectory() as work:
            code, report = self.run_cases(Path(work), cases, "out")
            self.assertEqual(code, 1)
            self.assertEqual(report["counts"], dict.fromkeys(("pass", "fail", "skip", "blocked"), 1))
            self.assertEqual(report["results"][1]["exit_code"], 7)
            self.assertRegex(report["runner_commit"], r"^[0-9a-f]{40}$")
            self.assertEqual(report["runner_version"], 1)
            self.assertTrue(report["python_version"])

    def test_run_002_seed_reproduces_artifact(self):
        program = (
            "import os, random; from pathlib import Path; "
            "Path(os.environ['VCLP_TEST_OUTPUT'], 'sample').write_text("
            "str(random.Random(int(os.environ['VCLP_TEST_SEED'])).randrange(100000)))"
        )
        cases = [{"id": "sample", "target": "host", "command": [sys.executable, "-c", program]}]
        with tempfile.TemporaryDirectory() as work:
            first = self.run_cases(Path(work), cases, "first")
            second = self.run_cases(Path(work), cases, "second")
            self.assertEqual(first, second)
            self.assertEqual(first[0], 0)
            self.assertEqual(first[1]["seed"], 42)
            self.assertIn("sample/sample", first[1]["results"][0]["artifacts"])

    def test_run_003_missing_fixture_never_executes(self):
        cases = [{"id": "bench", "target": "hil", "command": [
            sys.executable, "-c", "from pathlib import Path; Path('executed').touch()"
        ]}]
        with tempfile.TemporaryDirectory() as temporary:
            work = Path(temporary)
            code, report = self.run_cases(work, cases, "out")
            self.assertEqual(code, 2)
            self.assertEqual(report["results"][0]["status"], "blocked")
            self.assertIsNone(report["results"][0]["exit_code"])
            self.assertFalse((work / "executed").exists())
