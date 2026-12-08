"""Run a deterministic Virtual ECU scenario and persist a replayable trace."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from simulation.virtual_ecu import VirtualECU


def execute(payload: dict, seed: int) -> list[dict]:
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("expected scenario schema version 1")
    events = payload.get("events")
    until_ns = payload.get("until_ns")
    if not isinstance(events, list) or type(until_ns) is not int or until_ns < 0:
        raise ValueError("invalid scenario events or end time")
    ecu = VirtualECU(seed)
    ecu.boot()
    for event in events:
        if not isinstance(event, dict) or type(event.get("time_ns")) is not int or not 0 <= event["time_ns"] <= until_ns:
            raise ValueError("invalid scenario event time")
        kind = event.get("kind")
        time_ns = event["time_ns"]
        if kind == "task":
            ecu.schedule_task(time_ns, event["node"], event["core"], event["task"])
        elif kind == "fault":
            ecu.schedule_fault(time_ns, event["node"], event["fault"],
                               event.get("peer"), event.get("offset_ns"))
        elif kind == "send":
            try:
                data = bytes.fromhex(event["payload_hex"])
            except (KeyError, ValueError, TypeError) as error:
                raise ValueError("invalid hex payload") from error
            ecu.schedule_send(time_ns, event["source"], event["destination"],
                              data, event["delay_ns"])
        else:
            raise ValueError("unknown scenario event kind")
    ecu.run_until(until_ns)
    return ecu.trace


def run(manifest: Path, output: Path, seed: int) -> dict:
    manifest_bytes = manifest.read_bytes()
    manifest_hash = hashlib.sha256(manifest_bytes).hexdigest()
    try:
        trace = execute(json.loads(manifest_bytes), seed)
    except (ValueError, KeyError, TypeError) as error:
        report = {"schema_version": 1, "seed": seed,
                  "manifest_sha256": manifest_hash,
                  "outcome": "fail", "error": str(error)}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        raise ValueError(f"scenario rejected: {error}") from error
    encoded = json.dumps(trace, sort_keys=True, separators=(",", ":")).encode("utf-8")
    report = {
        "schema_version": 1,
        "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "seed": seed,
        "manifest_sha256": manifest_hash,
        "trace_sha256": hashlib.sha256(encoded).hexdigest(),
        "trace": json.loads(encoded),
        "outcome": "pass",
        "limitations": "host logical model; no native SDK app, target WCET or physical link evidence",
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        run(args.manifest, args.out, args.seed)
    except ValueError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
