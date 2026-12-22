"""Configure, build and test VCLP on a provisioned host CI runner."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from time import perf_counter_ns
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/host"
REPORT = ROOT / "out/host"


def summarize_junit(path):
    suite = ET.parse(path).getroot()
    if suite.tag != "testsuite":
        raise ValueError("expected JUnit testsuite")
    cases = []
    for case in suite.findall("testcase"):
        if case.find("failure") is not None or case.find("error") is not None:
            status = "fail"
        elif case.find("skipped") is not None:
            status = "skip"
        else:
            status = "pass"
        cases.append({"name": case.attrib["name"], "status": status})
    if not cases or len(cases) != int(suite.attrib["tests"]):
        raise ValueError("JUnit test count differs from testcase entries")
    return {"counts": {state: sum(case["status"] == state for case in cases)
                       for state in ("pass", "fail", "skip")}, "cases": cases}


def configure_command(args):
    configure = ["cmake", "--preset", "host"]
    if args.compatibility:
        configure.append("-DVCLP_HOST_COMPATIBILITY=ON")
    if args.native_library_integration and not args.compatibility:
        raise ValueError("native-only library integration requires --compatibility")
    if args.function_library_integration or args.native_library_integration:
        configure.extend(("-DVCLP_FN_LINK_PROBES=ON", "-DVCLP_FN_REG16_NATIVE_PREFIX=ON"))
        if args.function_library_integration:
            configure.append("-DVCLP_FN_REG16_MDF=ON")
    elif args.without_function_library:
        configure.append("-DVCLP_ENABLE_FUNCTION_LIBRARY=OFF")
    return configure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compatibility", action="store_true",
                        help="explicit unqualified Linux GNU host profile")
    library = parser.add_mutually_exclusive_group()
    library.add_argument("--function-library-integration", action="store_true",
                         help="include the FL08 link probes and connected REG-16 tests")
    library.add_argument("--without-function-library", action="store_true",
                         help="configure the central build with the optional library disabled")
    library.add_argument("--native-library-integration", action="store_true",
                         help="compatibility only: FL links and native/authorized REG-16, no MDF")
    args = parser.parse_args()
    try:
        configure = configure_command(args)
    except ValueError as error:
        parser.error(str(error))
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
    if args.compatibility:
        report.update(target="host_compatibility", profile="LINUX_HOST_COMPATIBILITY",
                      qualification_decision="NOT_EVALUATED", physical_target="NOT_RUN")
    commands = [
        configure,
        ["cmake", "--build", "--preset", "host"],
        ["ctest", "--preset", "host", "--output-junit", str(REPORT / "ctest.xml")],
    ]
    exit_code = 1
    started_ns = perf_counter_ns()
    try:
        for index, command in enumerate(commands):
            step_start = perf_counter_ns()
            result = subprocess.run(command, cwd=ROOT, env=environment)
            report["steps"].append({"command": command, "exit_code": result.returncode,
                                    "phase": ("configure", "build", "test")[index],
                                    "duration_ns": perf_counter_ns() - step_start})
            if index == 0 and result.returncode == 0:
                report["toolchain"] = json.loads((BUILD / "toolchain.json").read_text(encoding="utf-8"))
                rust_version = BUILD / "rust-version.txt"
                if rust_version.is_file():
                    report["toolchain"]["rust"] = rust_version.read_text(encoding="utf-8").strip()
            if result.returncode:
                exit_code = result.returncode
                break
        else:
            exit_code = 0
        if (REPORT / "ctest.xml").is_file():
            report["ctest"] = summarize_junit(REPORT / "ctest.xml")
        elif exit_code == 0:
            raise ValueError("CTest did not produce JUnit evidence")
        suffix = ".exe" if os.name == "nt" else ""
        binaries = [BUILD / (name + suffix) for name in
                    ("vclp_host_smoke", "vclp_abi_reference", "vclp_rust_reference",
                     "vclp_signal_store_reference")]
        for path in [REPORT / "ctest.xml", *binaries]:
            if not path.is_file():
                continue
            with path.open("rb") as artifact:
                digest = hashlib.file_digest(artifact, "sha256").hexdigest()
            report["artifacts"][path.relative_to(ROOT).as_posix()] = digest
        if exit_code == 0 and report.get("ctest", {}).get("counts", {}).get("fail") == 0:
            report["outcome"] = "pass"
        else:
            report["outcome"] = "fail"
            exit_code = exit_code or 1
    except (OSError, ValueError, KeyError, ET.ParseError) as error:
        report["error"] = str(error)
        exit_code = 1
    finally:
        report["duration_ns"] = perf_counter_ns() - started_ns
        (REPORT / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
