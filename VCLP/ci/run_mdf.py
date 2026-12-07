"""Run pinned MDF interoperability tests with machine-readable per-case evidence."""

from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import platform
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "out/mdf/tests.json"
sys.path.insert(0, str(ROOT))


class EvidenceResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = []

    def addSuccess(self, test):
        super().addSuccess(test)
        self.cases.append({"id": test.id(), "status": "pass"})

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.cases.append({"id": test.id(), "status": "fail",
                           "diagnostic": self._exc_info_to_string(err, test)})

    def addError(self, test, err):
        super().addError(test, err)
        self.cases.append({"id": test.id(), "status": "error",
                           "diagnostic": self._exc_info_to_string(err, test)})

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.cases.append({"id": test.id(), "status": "skip", "reason": reason})


def main() -> int:
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests/mdf"), pattern="test_*.py")
    result = unittest.TextTestRunner(verbosity=2, resultclass=EvidenceResult).run(suite)
    def installed_version(package):
        try:
            return version(package)
        except PackageNotFoundError:
            return None

    report = {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "working_tree_changes": subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=all", "--", "."],
            cwd=ROOT, text=True).splitlines(),
        "target": "Linux host" if platform.system() == "Linux" else platform.system(),
        "python": platform.python_version(),
        "asammdf": installed_version("asammdf"),
        "mdfreader": installed_version("mdfreader"),
        "cases": result.cases,
        "counts": {state: sum(case["status"] == state for case in result.cases)
                   for state in ("pass", "fail", "error", "skip")},
        "outcome": "pass" if result.wasSuccessful() and result.testsRun == len(result.cases) else "fail",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if report["outcome"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
