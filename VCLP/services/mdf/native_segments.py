"""Publish closed native writer artifacts through the shared MDF commit protocol."""
import hashlib
import json
import os

from services.mdf.session_probe import _sync_directory, commit_segment


def persist(path, data):
    pending = path.with_suffix(".tmp")
    with pending.open("xb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    pending.replace(path)
    _sync_directory(path.parent)


class NativeSegments:
    def __init__(self, root):
        self.root = root
        self.committed = {}
        self.committed_bytes = 0

    def publish(self, number, ready, *, plan_sha256=None, segment_plan=None, stage_hook=None):
        if number in self.committed or not ready.is_file():
            return False
        digest = hashlib.sha256(segment_plan).hexdigest() if segment_plan is not None else None
        if digest is not None:
            persist(self.root / f"segment_{number:06d}.plan.json", segment_plan)
        final = commit_segment(
            self.root, number, ready.rename, plan_sha256=plan_sha256,
            segment_plan_sha256=digest, stage_hook=stage_hook)
        self.committed[number] = final
        self.committed_bytes += final.stat().st_size
        return True


def manifest_prefix_hash(entries):
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
