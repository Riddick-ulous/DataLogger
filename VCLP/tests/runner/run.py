"""Run trusted, local VCLP test manifests and save per-case evidence."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys


def load_cases(payload):
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("expected manifest schema version 1")
    cases = payload.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("manifest must contain at least one case")
    ids = set()
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("case must be an object")
        case_id = case.get("id")
        if not isinstance(case_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", case_id):
            raise ValueError("invalid case ID")
        folded = case_id.casefold()
        if folded in ids:
            raise ValueError(f"{case_id}: duplicate case ID")
        ids.add(folded)
        if case.get("target") not in ("host", "sil", "hil"):
            raise ValueError(f"{case_id}: invalid target")
        command = case.get("command")
        if not isinstance(command, list) or not command or not all(isinstance(arg, str) and arg for arg in command):
            raise ValueError(f"{case_id}: expected nonempty argv")
        if "skip_reason" in case and (
            not isinstance(case["skip_reason"], str) or not case["skip_reason"].strip()
        ):
            raise ValueError(f"{case_id}: invalid skip reason")
        timeout = case.get("timeout_seconds", 60)
        if type(timeout) is not int or timeout <= 0:
            raise ValueError(f"{case_id}: expected positive integer timeout")
    return cases


def run_case(case, base, output, seed):
    entry = {
        "id": case["id"], "target": case["target"], "seed": seed,
        "command": case["command"], "exit_code": None, "artifacts": {},
    }
    if case["target"] == "hil":
        return dict(entry, status="blocked", reason="No verified board/fixture adapter configured")
    if "skip_reason" in case:
        return dict(entry, status="skip", reason=case["skip_reason"])

    case_dir = output / case["id"]
    case_dir.mkdir()
    environment = dict(os.environ, VCLP_TEST_SEED=str(seed), VCLP_TEST_OUTPUT=str(case_dir))
    log = case_dir / "output.log"
    with log.open("wb") as stream:
        try:
            result = subprocess.run(
                case["command"], cwd=base, env=environment, stdout=stream,
                stderr=subprocess.STDOUT, timeout=case.get("timeout_seconds", 60),
            )
            entry.update(status="pass" if result.returncode == 0 else "fail", exit_code=result.returncode)
        except subprocess.TimeoutExpired:
            entry.update(status="fail", reason="timeout")
        except OSError as error:
            entry.update(status="fail", reason=str(error))
    entry["log"] = log.relative_to(output).as_posix()
    for path in sorted(case_dir.rglob("*")):
        if path.is_file() and path.resolve().is_relative_to(case_dir) and not path.is_symlink():
            with path.open("rb") as artifact:
                entry["artifacts"][path.relative_to(output).as_posix()] = hashlib.file_digest(
                    artifact, "sha256"
                ).hexdigest()
    return entry


def run_manifest(manifest, output, seed):
    manifest = manifest.resolve()
    data = manifest.read_bytes()
    cases = load_cases(json.loads(data))
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    results = [run_case(case, manifest.parent, output, seed) for case in cases]
    counts = {status: sum(case["status"] == status for case in results)
              for status in ("pass", "fail", "skip", "blocked")}
    code = 1 if counts["fail"] else 2 if counts["blocked"] or not counts["pass"] else 0
    report = {
        "schema_version": 1, "seed": seed, "manifest_sha256": hashlib.sha256(data).hexdigest(),
        "runner_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[2],
            text=True).strip(),
        "runner_version": 1, "python_version": platform.python_version(),
        "platform": platform.system(), "machine": platform.machine(),
        "counts": counts, "exit_code": code, "results": results,
    }
    (output / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    arguments = parser.parse_args()
    try:
        return run_manifest(arguments.manifest, arguments.out, arguments.seed)
    except (ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
