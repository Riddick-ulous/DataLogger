#!/usr/bin/env python3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMMANDS = [
    ["python", "scripts/export_module_params.py", "--module", "modules.windows_system", "--output", "params/pi_params.toml"],
    ["python", "scripts/merge_params.py"],
    ["python", "scripts/gen_config.py"],
    ["python", "scripts/gen_log_layout.py"],
    ["python", "runtime/simulate_logging.py", "--cycles", "50"],
]

def main() -> None:
    for cmd in COMMANDS:
        print("->", " ".join(cmd))
        subprocess.check_call(cmd, cwd=ROOT)
    logs = sorted(Path(ROOT, "logs").glob("*.dlg"))
    if not logs:
        raise SystemExit("No log generated")
    latest = logs[-1]
    print("Inspecting", latest)
    subprocess.check_call(["python", "pc_tool_sim/inspect_log.py", str(latest)], cwd=ROOT)
    json_out = latest.with_suffix(".json")
    subprocess.check_call(["python", "pc_tool_sim/dlg_to_json.py", str(latest), "--output", str(json_out)], cwd=ROOT)
    subprocess.check_call([
        "python",
        "tests/verify_counter.py",
        "--log",
        str(latest),
        "--parameters",
        "build/parameters.toml",
        "--param-name",
        "testCounter",
    ], cwd=ROOT)


if __name__ == "__main__":
    main()
