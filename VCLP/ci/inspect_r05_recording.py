"""Inspect a native host recording and locate unverified release ranges."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.mdf.session_probe import scan_probe_session


def inspect(root, *, stopped=False):
    data = (root / "capture-plan.json").read_bytes()
    plan = json.loads(data)
    manifest_path = root / "manifest.json"
    manifest = json.loads(manifest_path.read_bytes()) if manifest_path.exists() else None
    # Use one manifest snapshot for both plan binding and payload verification.
    scan = scan_probe_session(root, manifest=manifest or {"schema_version": 1, "segments": []})
    complete = set(scan["complete"])
    if manifest is not None and manifest.get("plan_sha256") != hashlib.sha256(data).hexdigest():
        raise ValueError("recording plan hash mismatch")
    expected = {segment["file"] for segment in plan["segments"]}
    if not complete <= expected:
        raise ValueError("verified file outside the recording plan")
    gaps = [segment for segment in plan["segments"] if segment["file"] not in complete]
    report = json.loads((root / "shadow.json").read_bytes())
    status = report["status"]
    if (stopped and status == "OPEN") or (gaps and status == "COMPLETE"):
        status = "INCOMPLETE"
    return {"status": status, "verified_segments": sorted(complete), "unverified_ranges": gaps,
            "orphans": scan["orphan"], "contexts": plan["contexts"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--stopped", action="store_true", help="writer is known to have stopped")
    args = parser.parse_args()
    print(json.dumps(inspect(args.root, stopped=args.stopped), indent=2))
