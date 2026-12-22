"""Run existing host/Engineering suites in a separate, unqualified Linux profile."""
import argparse
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ci.run_fl08 import pins
from ci.run_host import summarize_junit
from ci.run_support import digest, source_identity
from ci.validate_runner_evidence import artifact_path, verify_artifacts

BUILD = ROOT / "build/host"
REQUIRED = {
    "host_smoke", "abi_c_cpp_reference", "abi_rust_reference",
    "signal_store_reference", "scheduler_host_reference", "lifecycle_host_reference",
    "native_host_app_run", "runtime_api_host", "runtime_capture_fixture",
    "can_acquisition", "native_can_tx", "function_library_link_c",
    "function_library_link_cpp", "REG16.native_prefix", "REG16.authorized_capture",
}
ENGINEERING = ("engineering", "calibration", "deployment", "logging", "virtual_ecu")
MDF_READER_CASE = "test_poc.MdfInteropProbe.test_independent_reader_checks_values_quality_and_time"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_ctest(host, junit, registered, revision, profile):
    require(host["target"] == "host_compatibility" and
            host["profile"] == host["toolchain"]["profile"] == "LINUX_HOST_COMPATIBILITY",
            "not compatibility evidence")
    require(host["commit"] == revision and not host["working_tree_changes"],
            "host evidence revision or clean checkout mismatch")
    summary = summarize_junit(junit)
    require(host["outcome"] == "pass" and host["ctest"] == summary and
            [step["exit_code"] for step in host["steps"]] == [0, 0, 0],
            "host build/test evidence mismatch")
    required = REQUIRED | ({"REG16.connected_mdf"} if profile == "engineering" else set())
    names = [case["name"] for case in summary["cases"]]
    scheduled = [case["name"] for case in registered["tests"]]
    require(len(names) == len(set(names)) == len(scheduled) and
            set(names) == set(scheduled) and required <= set(names),
            "missing, duplicate or unregistered CTest case")
    require(profile != "native" or "REG16.connected_mdf" not in names,
            "native profile unexpectedly includes MDF")
    require(summary["counts"]["fail"] == summary["counts"]["skip"] == 0,
            "compatibility CTest failures or skips")
    return summary


def validate_mdf(report, revision):
    require(report["commit"] == revision and not report["working_tree_changes"],
            "MDF evidence revision or clean checkout mismatch")
    cases = report["cases"]
    identities = [case["id"] for case in cases]
    require(len(identities) == len(set(identities)), "duplicate MDF test identity")
    counts = {state: sum(case["status"] == state for case in cases)
              for state in ("pass", "fail", "error", "skip")}
    require(counts == report["counts"] and sum(counts.values()) == len(cases) and
            report["outcome"] == "pass" and counts["fail"] == counts["error"] == 0,
            "MDF evidence contains failed or unaccounted tests")
    require(any(case["id"] == MDF_READER_CASE and case["status"] == "pass" for case in cases),
            "independent MDF readback was not executed")
    skipped = [case for case in cases if case["status"] == "skip"]
    require(len(skipped) == 1 and skipped[0]["id"].startswith("test_xcp_scoped_network.") and
            skipped[0]["reason"] == "set VCLP_SCOPED_XCPLITE to the scoped shared library",
            "unexpected MDF skip; only the external XCPlite case is outside this profile")
    return counts


def archive_host(out):
    target = out / "host"
    report = ROOT / "out/host/report.json"
    if report.is_file():
        host = json.loads(report.read_bytes())
        for name in host["artifacts"]:
            source = artifact_path(ROOT, name)
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
        verify_artifacts(target, host["artifacts"])
    for name in ("out/host/report.json", "build/host/toolchain.json",
                 "build/host/rust-version.txt", "build/host/Testing/Temporary/LastTest.log",
                 "build/host/Testing/Temporary/LastTestsFailed.log",
                 "build/host/reg16-authorized.json", "build/host/reg16-mdf.json"):
        source = ROOT / name
        if source.is_file():
            destination = target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, destination)
    mdf = BUILD / "reg16-mdf.json"
    if mdf.is_file():
        recording = json.loads(mdf.read_bytes()).get("recording")
        if recording:
            path = Path(recording).resolve()
            require(path.is_relative_to(BUILD.resolve()) and path.is_dir(),
                    "REG16 recording is not a retained build session")
            shutil.copytree(path, target / "reg16-session")


def run_stage(report, out, env, name, command, timeout):
    log = out / (name + ".log")
    started = time.monotonic()
    with log.open("wb") as stream:
        try:
            rc = subprocess.run(command, cwd=ROOT, env=env, stdout=stream,
                                stderr=subprocess.STDOUT, timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            stream.write(b"\nTIMEOUT: stage exceeded its declared bound\n")
            rc = 124
        except OSError as error:
            stream.write((str(error) + "\n").encode())
            rc = 125
    report["steps"].append({"name": name, "command": command, "exit_code": rc,
                            "duration_seconds": round(time.monotonic() - started, 6),
                            "log": log.name, "sha256": digest(log)})
    return rc


def record_toolchain(report, out, env, configured=False):
    if configured:
        cache = {}
        for line in (BUILD / "CMakeCache.txt").read_text().splitlines():
            if line and not line.startswith(("#", "//")) and "=" in line:
                key, _, value = line.partition("=")
                cache[key.split(":", 1)[0]] = value
        key = "toolchain"
        prefix = "version-"
    else:
        cache = {"CMAKE_C_COMPILER": env.get("CC", "cc"),
                 "CMAKE_CXX_COMPILER": env.get("CXX", "c++"),
                 "CMAKE_LINKER": "ld", "CMAKE_MAKE_PROGRAM": "ninja"}
        key = "toolchain_preflight"
        prefix = "preflight-version-"
    versions = report[key] = {}
    for name, command in (
        ("c", [cache["CMAKE_C_COMPILER"], "--version"]),
        ("cxx", [cache["CMAKE_CXX_COMPILER"], "--version"]),
        ("linker", [cache["CMAKE_LINKER"], "--version"]),
        ("cmake", ["cmake", "--version"]),
        ("ninja", [cache["CMAKE_MAKE_PROGRAM"], "--version"]),
        ("rust", ["rustc", "--version", "--verbose"]),
        ("python", [sys.executable, "--version"]),
        ("project-c", ["cc", "--version"]),
        ("project-cxx", ["c++", "--version"]),
    ):
        require(run_stage(report, out, env, prefix + name, command, 20) == 0,
                f"cannot identify {name} toolchain")
        versions[name] = (out / (prefix + name + ".log")).read_text().strip()


def engineering_tests(report, out, env):
    results = report["engineering_suites"] = {}
    for suite in ENGINEERING:
        result = out / (suite + ".json")
        rc = run_stage(report, out, env, suite,
                       [sys.executable, "-B", "ci/run_support.py", "--worker",
                        "tests/" + suite, "test_*.py", str(result)], 180)
        results[suite] = {"exit_code": rc, "result": json.loads(result.read_bytes()) if result.is_file() else None}
    mdf_rc = run_stage(report, out, env, "mdf", [sys.executable, "-B", "ci/run_mdf.py"], 180)
    mdf = ROOT / "out/mdf/tests.json"
    if mdf.is_file():
        shutil.copyfile(mdf, out / "mdf.json")
    require(all(item["exit_code"] == 0 and item["result"] and
                item["result"]["status"] == "PASS" and item["result"]["tests_run"] > 0
                for item in results.values()), "Engineering suite failed, skipped or was not executed")
    require(mdf_rc == 0 and mdf.is_file(), "MDF suite failed or lacks evidence")
    report["mdf_counts"] = validate_mdf(json.loads(mdf.read_bytes()), report["source"]["commit"])
    report["mdf_scope"] = "APPLICABLE_PASS_EXTERNAL_XCPLITE_NOT_RUN"
    connected = json.loads((BUILD / "reg16-mdf.json").read_bytes())
    require(connected["status"] == connected["mdf"]["status"] == "PASS",
            "connected REG16 independent readback not proven")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=("native", "engineering"), required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--expected-commit", required=True)
    args = parser.parse_args()
    out = args.out.resolve()
    if out.is_relative_to(ROOT.parent):
        parser.error("evidence directory must be outside the repository")
    out.mkdir(parents=True, exist_ok=False)
    report = {"schema_version": 1, "profile": "LINUX_HOST_COMPATIBILITY",
              "scope": args.profile, "status": "BLOCKED", "fl08_qualification": "NOT_RUN",
              "physical_target": "NOT_RUN", "platform": platform.platform(),
              "external_cdf": "NOT_RUN", "external_xcplite": "NOT_RUN",
              "steps": [], "toolchain": {}}
    started = time.monotonic()
    test_paths = os.pathsep.join(map(str, (ROOT, ROOT / "platform/rk3506/transport")))
    env = dict(os.environ, PYTHONPATH=test_paths, PYTHONDONTWRITEBYTECODE="1",
               QT_QPA_PLATFORM="offscreen", VCLP_REFERENCE_BUILD=str(BUILD),
               VCLP_DEPLOYMENT_OWNER=str(BUILD / "vclp_native_deployment_owner"))
    env.pop("VCLP_CDF_DTD", None)
    env.pop("VCLP_SCOPED_XCPLITE", None)
    attempted_host = False
    try:
        report["source"] = source_identity(ROOT, args.expected_commit)
        require(report["source"]["mode"] == "git", "complete clean checkout required")
        require(not BUILD.exists() and not (ROOT / "out/host").exists() and
                not (ROOT / "out/mdf").exists(), "fresh build/evidence paths required")
        require(platform.python_version() == "3.12.14", "CPython 3.12.14 required")
        paths = [ROOT / "ci/requirements.txt"]
        if args.profile == "engineering":
            paths += [ROOT / "ci/mdf-poc-requirements.txt", ROOT / "engineering/ui/requirements.txt"]
        report["dependencies"] = pins(sys.executable, paths)
        record_toolchain(report, out, env)
        report["status"] = "FAIL"
        attempted_host = True
        flag = "--native-library-integration" if args.profile == "native" else "--function-library-integration"
        rc = run_stage(report, out, env, "host", [sys.executable, "-B", "ci/run_host.py",
                       "--compatibility", flag], 420 if args.profile == "native" else 540)
        require(rc == 0, "native configure/build/CTest failed")
        record_toolchain(report, out, env, configured=True)
        require(run_stage(report, out, env, "ctest-registration",
                          ["ctest", "--preset", "host", "--show-only=json-v1"], 30) == 0,
                "cannot enumerate configured CTests")
        host = json.loads((ROOT / "out/host/report.json").read_bytes())
        report["ctest"] = validate_ctest(host, ROOT / "out/host/ctest.xml",
                                        json.loads((out / "ctest-registration.log").read_bytes()),
                                        args.expected_commit, args.profile)
        if args.profile == "engineering":
            engineering_tests(report, out, env)
        report["source_after"] = source_identity(ROOT, args.expected_commit)
        require(report["source_after"]["mode"] == "git", "source changed during run")
        report["status"] = "COMPATIBILITY_PASS"
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        report["error"] = str(error)
    finally:
        if attempted_host:
            try:
                archive_host(out)
            except (OSError, ValueError, KeyError) as error:
                report.update(status="FAIL", archive_error=str(error))
        report["duration_seconds"] = round(time.monotonic() - started, 6)
        report["artifacts"] = {p.relative_to(out).as_posix(): digest(p)
                               for p in sorted(out.rglob("*")) if p.is_file()}
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"profile": args.profile, "status": report["status"],
                      "error": report.get("error"), "duration_seconds": report["duration_seconds"]}))
    return 0 if report["status"] == "COMPATIBILITY_PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
