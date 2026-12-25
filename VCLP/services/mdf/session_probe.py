"""Crash-observable MDF segment commit probe, not the production session manager."""

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Callable


def _sync_directory(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def commit_segment(root: Path, number: int, write_segment: Callable[[Path], None], *,
                   interrupt_after_segment: bool = False,
                   stage_hook: Callable[[str], None] | None = None,
                   plan_sha256: str | None = None,
                   segment_plan_sha256: str | None = None,
                   update_manifest=None) -> Path:
    """Finalize an MDF file before atomically recording its checksum."""
    if type(number) is not int or not 0 <= number <= 999_999:
        raise ValueError("segment number must fit the six-digit manifest identifier")
    root.mkdir(parents=True, exist_ok=True)
    name = f"segment_{number:06d}.mf4"
    final = root / name
    pending = root / f"segment_{number:06d}.open.mf4"
    if final.exists() or pending.exists():
        raise FileExistsError(name)
    write_segment(pending)
    with pending.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        os.fsync(stream.fileno())
    if stage_hook:
        stage_hook("after_open_sync")
    manifest_path = root / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"schema_version": 1, "segments": []}
    if plan_sha256 is not None:
        if manifest.get("plan_sha256", plan_sha256) != plan_sha256:
            raise ValueError("recording plan hash mismatch")
        manifest["plan_sha256"] = plan_sha256
    entry = {"name": name, "sha256": digest, "status": "COMPLETE"}
    if segment_plan_sha256 is not None:
        entry["plan_sha256"] = segment_plan_sha256
    if update_manifest is None:
        manifest["segments"].append(entry)
    else:
        update_manifest(manifest, entry, pending.stat().st_size)
    pending.rename(final)
    _sync_directory(root)
    if stage_hook:
        stage_hook("after_segment_rename")
    if interrupt_after_segment:
        return final  # test-only crash injection before manifest commit
    publish_manifest(root, manifest, stage_hook=stage_hook)
    return final


def publish_manifest(root, manifest, *, stage_hook=None):
    manifest_path = root / "manifest.json"
    temporary_manifest = root / "manifest.json.tmp"
    with temporary_manifest.open("w", encoding="utf-8") as stream:
        json.dump(manifest, stream, sort_keys=True)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    if stage_hook:
        stage_hook("after_manifest_temp_sync")
    temporary_manifest.replace(manifest_path)
    _sync_directory(root)
    if stage_hook:
        stage_hook("after_manifest_replace")


def commit_probe_segment(root: Path, number: int, *, interrupt_after_segment: bool = False,
                         stage_hook: Callable[[str], None] | None = None) -> Path:
    """Existing small writer probe using the common segment commit path."""
    from services.mdf.poc import write_probe

    return commit_segment(root, number, write_probe,
                          interrupt_after_segment=interrupt_after_segment,
                          stage_hook=stage_hook)


def scan_probe_session(root: Path, *, manifest=None) -> dict[str, list[str]]:
    """Report incomplete or mismatched files; never invent their contents."""
    if manifest is None:
        manifest_path = root / "manifest.json"
        try:
            manifest = json.loads(manifest_path.read_bytes())
        except FileNotFoundError:
            manifest = {"schema_version": 1, "segments": []}
    if manifest.get("schema_version") != 1 or not isinstance(manifest.get("segments"), list):
        raise ValueError("invalid session manifest")
    listed = set()
    result: dict[str, list[str]] = {"complete": [], "missing": [], "checksum_mismatch": [],
                                    "orphan": [], "open": []}
    for item in manifest["segments"]:
        if not isinstance(item, dict):
            raise ValueError("invalid segment entry")
        name = item.get("name")
        if not isinstance(name, str) or not re.fullmatch(r"segment_[0-9]{6}\.mf4", name):
            raise ValueError("invalid segment name")
        if item.get("status") != "COMPLETE" or not isinstance(item.get("sha256"), str) or not re.fullmatch(
            r"[0-9a-f]{64}", item["sha256"]
        ):
            raise ValueError("invalid segment commit metadata")
        if name in listed:
            raise ValueError("duplicate segment name")
        listed.add(name)
        path = root / name
        if path.is_symlink():
            result["checksum_mismatch"].append(name)
        elif not path.is_file():
            result["missing"].append(name)
        else:
            if "stream_id" in item:
                capture_min, capture_max = item.get("capture_min_ns"), item.get("capture_max_ns")
                if (not isinstance(item.get("stream_id"), str) or not item["stream_id"] or
                        type(item.get("sequence")) is not int or item["sequence"] < 0 or
                        type(item.get("record_count")) is not int or item["record_count"] < 0 or
                        type(item.get("file_size")) is not int or item["file_size"] != path.stat().st_size or
                        type(capture_min) is not int or type(capture_max) is not int or
                        not 0 <= capture_min <= capture_max < 2**64 or
                        not isinstance(item.get("dependencies", []), list)):
                    result["checksum_mismatch"].append(name)
                    continue
                dependencies = item.get("dependencies", [])
                if any(not isinstance(dependency, str) or not dependency or
                       (root / dependency).is_symlink() or not (root / dependency).is_file()
                       for dependency in dependencies):
                    result["missing"].append(name)
                    continue
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            if "plan_sha256" in item:
                plan = root / path.with_suffix(".plan.json").name
                if plan.is_symlink() or not plan.is_file() or (
                        hashlib.sha256(plan.read_bytes()).hexdigest() != item["plan_sha256"]):
                    result["checksum_mismatch"].append(name)
                    continue
            result["complete" if digest == item["sha256"] else "checksum_mismatch"].append(name)
    result["orphan"] = sorted(p.name for p in root.glob("segment_*.mf4")
                              if p.name not in listed and not p.name.endswith(".open.mf4"))
    result["open"] = sorted(p.name for p in root.glob("segment_*.open.mf4"))
    return result
