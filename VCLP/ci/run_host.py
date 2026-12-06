"""Configure, build and test VCLP on a provisioned host CI runner."""

import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/host"
REPORT = ROOT / "out/host"


def main():
    if BUILD.exists():
        shutil.rmtree(BUILD)
    REPORT.mkdir(parents=True, exist_ok=True)
    (REPORT / "ctest.xml").unlink(missing_ok=True)
    environment = dict(os.environ, VCLP_PYTHON=sys.executable)
    report = {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "working_tree_changes": subprocess.check_output(
            ["git", "status", "--porcelain", "--untracked-files=all", "--", "."],
            cwd=ROOT, text=True
        ).splitlines(),
        "target": "host",
        "platform": platform.system(),
        "machine": platform.machine(),
        "steps": [],
        "artifacts": {},
        "outcome": "fail",
    }
    commands = [
        ["cmake", "--preset", "host"],
        ["cmake", "--build", "--preset", "host"],
        ["ctest", "--preset", "host", "--output-junit", str(REPORT / "ctest.xml")],
    ]
    exit_code = 1
    try:
        for index, command in enumerate(commands):
            result = subprocess.run(command, cwd=ROOT, env=environment)
            report["steps"].append({"command": command, "exit_code": result.returncode})
            if index == 0 and result.returncode == 0:
                report["toolchain"] = json.loads((BUILD / "toolchain.json").read_text(encoding="utf-8"))
                rust_version = BUILD / "rust-version.txt"
                if rust_version.is_file():
                    report["toolchain"]["rust"] = rust_version.read_text(encoding="utf-8").strip()
            if result.returncode:
                return result.returncode
        suffix = ".exe" if os.name == "nt" else ""
        binaries = [BUILD / (name + suffix) for name in
                    ("vclp_host_smoke", "vclp_abi_reference", "vclp_rust_reference")]
        for path in [REPORT / "ctest.xml", *(binary for binary in binaries if binary.is_file())]:
            with path.open("rb") as artifact:
                digest = hashlib.file_digest(artifact, "sha256").hexdigest()
            report["artifacts"][path.relative_to(ROOT).as_posix()] = digest
        report["outcome"] = "pass"
        exit_code = 0
    except OSError as error:
        report["error"] = str(error)
    finally:
        (REPORT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
