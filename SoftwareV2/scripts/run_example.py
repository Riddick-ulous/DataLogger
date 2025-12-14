#!/usr/bin/env python3
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COMMANDS = [
    ["python", "scripts/merge_params.py"],
    ["python", "scripts/gen_config.py"],
    ["python", "runtime/simulate_logging.py", "--cycles", "50"],
]

def main() -> None:
    for cmd in COMMANDS:
        print("->", " ".join(cmd))
        subprocess.check_call(cmd, cwd=ROOT)
    logs = sorted(Path(ROOT, "logs").glob("*.dlg"))
    if logs:
        latest = logs[-1]
        print("Inspecting", latest)
        subprocess.check_call(["python", "pc_tool_sim/inspect_log.py", str(latest)], cwd=ROOT)

if __name__ == "__main__":
    main()
