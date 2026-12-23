"""Resolve verified calibration artifacts for a native Engineering segment."""
import hashlib
import json
import re

from core.datasets.revision import Dataset, checkpoints_from_events
from services.mdf.native_segments import manifest_prefix_hash
from services.mdf.session_probe import scan_probe_session


def _verified_calibration_events(root, plan):
    events = list(plan["calibration_events"])
    for kind, prefix in plan.get("online_events", {}).items():
        if kind not in {"calibration-events", "logging-events"}:
            raise ValueError("invalid native event stream name")
        nested = root / kind
        index = json.loads((nested / "manifest.json").read_bytes())
        count = prefix["count"]
        entries = index["segments"][:count]
        if len(entries) != count or manifest_prefix_hash(entries) != prefix["prefix_sha256"]:
            raise ValueError("unverified native event manifest prefix")
        verified = scan_probe_session(nested, manifest={**index, "segments": entries})["complete"]
        if len(verified) != count:
            raise ValueError("unverified native event segment")
        if kind == "calibration-events":
            for name in verified:
                event_plan = json.loads((nested / name.replace(".mf4", ".plan.json")).read_bytes())
                events.extend(event_plan["events"])
    return events


def resolve_calibration(root, segment, catalog):
    manifest = json.loads((root / "manifest.json").read_bytes())
    if segment not in scan_probe_session(root, manifest=manifest)["complete"]:
        raise ValueError("unverified native recording segment")
    entry = next(item for item in manifest["segments"] if item["name"] == segment)
    if "plan_sha256" in entry:
        raw = (root / segment.replace(".mf4", ".plan.json")).read_bytes()
        digest = entry["plan_sha256"]
    else:
        raw = (root / "capture-plan.json").read_bytes()
        digest = manifest.get("plan_sha256")
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("native recording plan hash mismatch")
    plan = json.loads(raw)
    if plan["source"]["catalog"] != catalog.sha256:
        raise ValueError("native recording Catalog mismatch")
    for key, name in (("calibration_mdf_sha256", "calibration-events.mf4"),
                      ("lifecycle_mdf_sha256", "logging-events.mf4")):
        event_digest = plan.get(key)
        if event_digest is not None:
            event_file = root / name
            if event_file.is_symlink() or not event_file.is_file() or (
                    hashlib.sha256(event_file.read_bytes()).hexdigest() != event_digest):
                raise ValueError(f"unverified native event MDF: {name}")
    for key, name in (("raw_can", "raw-can.mf4"), ("system_core", "system-core.mf4")):
        artifact = plan.get(key)
        if artifact and "sha256" in artifact:
            path = root / name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"missing native {key} MDF")
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != artifact["sha256"]:
                    raise ValueError(f"unverified native {key} MDF")
    for item in (plan.get("system_core") or {}).get("segments", []):
        name = item["name"]
        if not re.fullmatch(r"system-core(?:-[0-9]{6})?\.mf4", name):
            raise ValueError("invalid native System Core artifact name")
        path = root / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing native System Core segment")
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != item["sha256"]:
                raise ValueError("unverified native System Core segment")
    raw_can = plan.get("raw_can") or {}
    if "manifest_sha256" in raw_can:
        nested = root / "raw-can"
        raw_manifest = (nested / "manifest.json").read_bytes()
        if hashlib.sha256(raw_manifest).hexdigest() != raw_can["manifest_sha256"]:
            raise ValueError("unverified native CAN manifest")
        if len(scan_probe_session(nested, manifest=json.loads(raw_manifest))["complete"]) != raw_can["segments"]:
            raise ValueError("unverified native CAN segment")
    for kind, diagnostic in plan.get("lookup_diagnostics", {}).items():
        if kind not in {"D3", "D4"}:
            raise ValueError("invalid native lookup artifact name")
        if "manifest_sha256" in diagnostic:
            nested = root / kind
            raw_manifest = (nested / "manifest.json").read_bytes()
            if hashlib.sha256(raw_manifest).hexdigest() != diagnostic["manifest_sha256"]:
                raise ValueError("unverified native lookup manifest")
            nested_result = scan_probe_session(nested, manifest=json.loads(raw_manifest))
            if len(nested_result["complete"]) != diagnostic["segments"]:
                raise ValueError("unverified native lookup segment")
        if "sha256" in diagnostic:
            path = root / f"{kind}.mf4"
            if path.is_symlink() or not path.is_file():
                raise ValueError("missing native lookup MDF")
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != diagnostic["sha256"]:
                    raise ValueError("unverified native lookup MDF")
    references = {}
    revisions = plan["revision_references"]
    if len(revisions) > 32 or set(revisions.values()) != set(range(1, len(revisions) + 1)):
        raise ValueError("invalid native revision dictionary")
    for identity, reference in revisions.items():
        if not re.fullmatch(r"[a-f0-9]{64}", identity):
            raise ValueError("invalid native dataset identity")
        path = root / f"dataset-{identity}.json"
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing native dataset artifact")
        references[reference] = Dataset.load(catalog, path.read_bytes(), identity)
    events = _verified_calibration_events(root, plan)
    parent = plan.get("parent_calibration_history")
    if parent is not None:
        # Child groups bind to a sibling parent session. Its final capture
        # plan is mutable while recording is open, but becomes authoritative
        # only when its checksum is committed into the closed parent manifest.
        parent_root = root.parent
        if (parent.get("recording_session_id") != plan.get("parent_recording_session_id") or
                type(parent.get("event_start_index")) is not int or parent["event_start_index"] < 0):
            raise ValueError("invalid parent calibration history reference")
        end = parent.get("event_end_index")
        if type(end) is not int or end < parent["event_start_index"]:
            raise ValueError("invalid parent calibration history interval")
        parent_manifest_path = parent_root / "manifest.json"
        if parent_manifest_path.is_symlink() or not parent_manifest_path.is_file():
            raise ValueError("missing parent recording manifest")
        parent_manifest = json.loads(parent_manifest_path.read_bytes())
        if not scan_probe_session(parent_root, manifest=parent_manifest)["complete"]:
            raise ValueError("unverified parent recording session")
        parent_plan_path = parent_root / "capture-plan.json"
        parent_digest = parent_manifest.get("plan_sha256")
        if (not parent_digest or parent_plan_path.is_symlink() or not parent_plan_path.is_file() or
                hashlib.sha256(parent_plan_path.read_bytes()).hexdigest() != parent_digest):
            raise ValueError("missing or corrupt manifest-bound final parent history plan")
        parent_plan = json.loads(parent_plan_path.read_bytes())
        if (parent_plan.get("recording_session_id") != parent["recording_session_id"] or
                parent_plan["source"]["catalog"] != catalog.sha256):
            raise ValueError("parent recording identity or Catalog mismatch")
        parent_events = _verified_calibration_events(parent_root, parent_plan)
        if parent_plan.get("calibration_event_count") != len(parent_events):
            raise ValueError("parent calibration event history is incomplete")
        start = parent["event_start_index"]
        if end > len(parent_events):
            raise ValueError("parent calibration history reference is outside verified history")
        child_start = checkpoints_from_events(bytes.fromhex(item["record_v1"]) for item in events)
        parent_before = checkpoints_from_events(bytes.fromhex(item["record_v1"])
                                                for item in parent_events[:parent["event_start_index"]])
        if len(child_start) != 1 or not parent_before or child_start[0][1] != parent_before[-1][1]:
            raise ValueError("parent history does not verify the child's start Dataset")
        events.extend(parent_events[start:end])
    checkpoints = checkpoints_from_events(bytes.fromhex(item["record_v1"]) for item in events)
    if not checkpoints or any(identity not in revisions for _, identity in checkpoints):
        raise ValueError("missing native checkpoint artifacts")
    return references, checkpoints
