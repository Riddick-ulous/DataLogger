#!/usr/bin/env python3
import subprocess
from pathlib import Path

SYSADMIN_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = SYSADMIN_ROOT.parent
PROJECTS_DIR = REPO_ROOT / "projects"
DEFAULT_PROJECT = "PICU_A100"
PROJECT_ROOT = PROJECTS_DIR / DEFAULT_PROJECT
RUNTIME_ROOT = PROJECT_ROOT / "firmware" / "runtime"
DEVICE_ROOT = REPO_ROOT / "devices" / "local-sim"
SYSINSPECT_ROOT = REPO_ROOT / "sysinspect"

COMMANDS = [
    ([
        "python",
        "scripts/deploy_project.py",
        "--project", DEFAULT_PROJECT,
        "--device-root", str(DEVICE_ROOT),
        "--device-name", "LocalRasPiSim",
        "--device-id", "local-sim",
    ], SYSADMIN_ROOT),
    ([
        "python",
        str(RUNTIME_ROOT / "simulate_logging.py"),
        "--cycles", "50",
        "--device-root", str(DEVICE_ROOT),
    ], RUNTIME_ROOT),
]

def main() -> None:
    for cmd, cwd in COMMANDS:
        print("->", " ".join(cmd))
        subprocess.check_call(cmd, cwd=cwd)
    log_dir = DEVICE_ROOT / "logs"
    logs = sorted(log_dir.glob("*.dlg"))
    if not logs:
        raise SystemExit("No log generated")
    latest = logs[-1]
    print("Inspecting", latest)
    subprocess.check_call(["python", "tools/inspect_log.py", str(latest)], cwd=SYSINSPECT_ROOT)
    json_out = latest.with_suffix(".json")
    subprocess.check_call(
        ["python", "tools/dlg_to_json.py", str(latest), "--output", str(json_out)],
        cwd=SYSINSPECT_ROOT,
    )
    subprocess.check_call([
        "python",
        "tests/verify_counter.py",
        "--log",
        str(latest),
        "--parameters",
        str(SYSADMIN_ROOT / "build" / "parameters.toml"),
        "--param-name",
        "testCounter",
    ], cwd=SYSADMIN_ROOT)


if __name__ == "__main__":
    main()
