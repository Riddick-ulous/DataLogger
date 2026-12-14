"""Run FL08 through the published library runner and the central host suites."""

import argparse
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FROZEN = "a1ce3f8008ff25e162fdc4c3e7db8d2ab3b16493"
SUITES = ("app_state", "calibration", "catalog", "deployment", "engineering",
          "infrastructure", "loader", "logging", "mdf", "measurement", "runner",
          "sil", "standards", "virtual_ecu", "wire")
REG16 = {"REG16.native_prefix", "REG16.authorized_capture", "REG16.connected_mdf"}
LINK = {"function_library_link_c", "function_library_link_cpp"}


def hashes(root, paths):
    result = {}
    for path in paths:
        with path.open("rb") as stream:
            name = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
            result[name] = file_digest(stream, "sha256").hexdigest()
    return result


def pins(python, paths):
    expected = {}
    for path in paths:
        for line in path.read_text().splitlines():
            if line and not line.startswith("#"):
                package, version = line.split("==")
                expected[package] = version
    actual = json.loads(subprocess.check_output(
        [str(python), "-c", "import importlib.metadata as m, json, sys; "
         "print(json.dumps({p:m.version(p) for p in sys.argv[1:]}))", *expected], text=True))
    if actual != expected:
        raise ValueError(f"{python}: dependency versions differ from pins: {actual}")
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="new directory outside the repository")
    parser.add_argument("--fl-python", type=Path, required=True)
    parser.add_argument("--mdf-python", type=Path, required=True)
    parser.add_argument("--xcplite", type=Path, required=True, help="checkout of the pinned upstream source")
    parser.add_argument("--cdf-dtd", type=Path, required=True)
    args = parser.parse_args()
    out, checkout = args.out.absolute(), args.out.absolute() / "checkout"
    repo = ROOT.parent
    if out.resolve().is_relative_to(repo):
        parser.error("--out must be outside the repository")
    out.mkdir(parents=True, exist_ok=False)
    report = {"status": "BLOCKED", "steps": [], "frozen_library": FROZEN}
    source = checkout / "VCLP"
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", QT_QPA_PLATFORM="offscreen")
    attached = False

    def run(name, *command, cwd=source):
        command = list(map(str, command))
        log = out / f"{name}.log"
        with log.open("wb") as stream:
            result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
        report["steps"].append({"name": name, "command": command, "cwd": str(cwd),
                                "exit_code": result.returncode, "log": log.name})
        result.check_returncode()
        return log

    try:
        # Keep interpreter symlinks inside their original venvs.
        fl, mdf = args.fl_python.absolute(), args.mdf_python.absolute()
        env["VCLP_CDF_DTD"] = str(args.cdf_dtd.resolve(strict=True))
        report["dependencies"] = {
            "function_library": pins(fl, [ROOT / "sdk/functions/requirements-fl03.txt"]),
            "mdf_and_qt": pins(mdf, [ROOT / "ci/mdf-poc-requirements.txt", ROOT / "engineering/ui/requirements.txt"]),
        }
        run("checkout", "git", "worktree", "add", "--detach", checkout, "HEAD", cwd=repo)
        attached = True
        report["source_revision"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=source, text=True).strip()
        run("frozen-library", "git", "diff", "--exit-code", FROZEN, "HEAD", "--", "sdk/functions")
        run("plan", mdf, "validate_plan.py")
        run("policy", mdf, "ci/check_policy.py")
        run("structured", mdf, "ci/check_structured_calibration_spec.py", "--rustc", "rustc")
        report["status"] = "FAIL"

        run("fl01-fl07", fl, "-B", "tools/run_tests.py", "--generator", "Ninja", "--out", out / "library",
            cwd=source / "sdk/functions")
        report["xcplite_source"] = next(
            item["version"] for item in json.loads((source / "third_party/inventory.json").read_bytes())["components"]
            if item["name"] == "XCPlite")
        run("xcplite-export", mdf, "third_party/xcplite/prepare_readonly.py", args.xcplite.resolve(), out / "xcp")
        run("xcplite-configure", "cmake", "-S", out / "xcp", "-B", out / "xcp-build",
            "-DBUILD_SHARED_LIBS=ON", "-DCMAKE_BUILD_TYPE=Release")
        run("xcplite-build", "cmake", "--build", out / "xcp-build")
        env["VCLP_SCOPED_XCPLITE"] = str(out / "xcp-build/libxcplite.so")

        host_report = source / "out/host/report.json"
        build = source / "build/host"
        run("central-without-library", mdf, "ci/run_host.py", "--without-function-library")
        disabled = report["host_without_library"] = json.loads(host_report.read_bytes())
        disabled_cases = {case["name"] for case in disabled["ctest"]["cases"]}
        if (disabled["ctest"]["counts"]["skip"] or (REG16 | LINK) & disabled_cases
                or (build / "sdk/functions").exists()):
            raise ValueError("library-disabled central build did not execute only the non-library suites")
        disabled_report = out / "host-without-library.json"
        shutil.copyfile(host_report, disabled_report)
        shutil.copyfile(host_report.with_name("ctest.xml"), out / "host-without-library-ctest.xml")

        run("central", mdf, "ci/run_host.py", "--function-library-integration")
        report["host"] = json.loads(host_report.read_bytes())
        passed = {case["name"] for case in report["host"]["ctest"]["cases"] if case["status"] == "pass"}
        if not (disabled_cases | REG16 | LINK) <= passed or report["host"]["ctest"]["counts"]["skip"]:
            raise ValueError("central qualification did not execute all required CTest cases")

        env["VCLP_DEPLOYMENT_OWNER"] = str(build / "vclp_native_deployment_owner")
        env["VCLP_REFERENCE_BUILD"] = str(build)
        for suite in SUITES:
            log = run(suite, mdf, "-m", "unittest", "discover", "-s", f"tests/{suite}", "-v")
            if "OK (skipped" in log.read_text(errors="replace"):
                raise ValueError(f"{suite}: qualification requires all applicable tests to execute")
        run("admission", mdf, "ci/check_function_library_admission.py")
        run("selective-reg14", mdf, "-m", "simulation.virtual_ecu.reference_sil", "--build", build,
            "--root", out / "reg14-session", "--network", "--full-window", "--selective", "--multicast")

        for file in ("reg16-authorized.json", "reg16-mdf.json"):
            shutil.copyfile(build / file, out / file)
        mdf_report = json.loads((out / "reg16-mdf.json").read_bytes())
        shutil.copytree(mdf_report["recording"], out / "reg16-session")
        report["hashes"] = hashes(out, [host_report, disabled_report, out / "host-without-library-ctest.xml",
                                       out / "library/report.json",
                                       out / "library/resource-report.json", out / "reg16-authorized.json",
                                       out / "reg16-mdf.json", out / "selective-reg14.log", out / "admission.log",
                                       out / "xcp-build/libxcplite.so", args.cdf_dtd,
                                       build / "vclp_reference_vehicle", build / "vclp_fn_reg16_authorized"])
        report["status"] = "PASS"
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        report["error"] = str(error)
        print(error)
    finally:
        if attached:
            subprocess.run(["git", "worktree", "remove", "--force", str(checkout)], cwd=repo, check=True)
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
