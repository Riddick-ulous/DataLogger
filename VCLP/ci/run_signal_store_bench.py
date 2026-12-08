"""Capture WP1.04 host reference measurements after the pinned host build."""

import json
from pathlib import Path
import platform
import re
import subprocess


ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / ("build/host/vclp_signal_store_reference.exe" if platform.system() == "Windows"
                 else "build/host/vclp_signal_store_reference")
REPORT = ROOT / "out/host/signal-store-bench.json"


def main() -> int:
    process = subprocess.run([str(BINARY)], cwd=ROOT, capture_output=True, text=True)
    metrics = dict(re.findall(r"([a-z_]+)=([0-9]+)", process.stdout))
    expected = {"reserved_slot_bytes", "publish_read_pairs", "elapsed_ns", "allocation_delta"}
    outcome = "pass" if process.returncode == 0 and expected <= metrics.keys() and int(
        metrics.get("allocation_delta", "-1")
    ) == 0 else "fail"
    report = {
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "target": f"{platform.system()} {platform.machine()} host",
        "command": [str(BINARY.relative_to(ROOT))],
        "exit_code": process.returncode,
        "metrics": {key: int(value) for key, value in metrics.items()},
        "outcome": outcome,
        "limitations": "host reference only; not target WCET, allocation or blocking evidence",
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if outcome != "pass":
        print(process.stdout + process.stderr)
    return 0 if outcome == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
