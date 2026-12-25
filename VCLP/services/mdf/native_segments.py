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
    def __init__(self, root, *, stream_id=None):
        self.root = root
        self.stream_id = stream_id or root.name
        self.committed = {}
        self.committed_bytes = 0
        manifest_path = root / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes()) if manifest_path.exists() else {}
        for entry in manifest.get("segments", []):
            name = entry.get("name")
            if isinstance(name, str) and (root / name).is_file():
                try:
                    sequence = int(name.removeprefix("segment_").removesuffix(".mf4"))
                except ValueError:
                    raise ValueError("invalid existing native segment sequence") from None
                self.committed[sequence] = root / name
                self.committed_bytes += entry.get("file_size", (root / name).stat().st_size)
        self.next_sequence = max(int(manifest.get("next_sequence", 0)),
                                 max(self.committed, default=-1) + 1)
        self.evicted_segments = int(manifest.get("evicted_segments", 0))

    def publish(self, number, ready, *, plan_sha256=None, segment_plan=None, stage_hook=None,
                metadata=None, dependencies=()):
        if not ready.is_file():
            return False
        if type(number) is not int or number < 0 or self.next_sequence > 999_999:
            raise ValueError("invalid native segment sequence")
        metadata_path = ready.with_name(ready.name + ".metadata.json")
        if metadata is None and metadata_path.is_file():
            metadata = json.loads(metadata_path.read_bytes())
        metadata = self._metadata(metadata, dependencies)
        digest = hashlib.sha256(segment_plan).hexdigest() if segment_plan is not None else None
        sequence = self.next_sequence
        if digest is not None:
            persist(self.root / f"segment_{sequence:06d}.plan.json", segment_plan)

        def append_metadata(manifest, entry, size):
            entry.update(sequence=sequence, stream_id=self.stream_id, file_size=size,
                         dependencies=list(dependencies), **metadata)
            manifest.setdefault("segments", []).append(entry)
            manifest["next_sequence"] = sequence + 1

        final = commit_segment(
            self.root, sequence, ready.rename, plan_sha256=plan_sha256,
            segment_plan_sha256=digest, stage_hook=stage_hook,
            update_manifest=append_metadata)
        if metadata_path.is_file():
            metadata_path.unlink()
        self.committed[sequence] = final
        self.committed_bytes += final.stat().st_size
        self.next_sequence = sequence + 1
        return True

    @staticmethod
    def _metadata(metadata, dependencies):
        if metadata is None:
            return {}
        fields = {"record_count", "capture_min_ns", "capture_max_ns", "source_min_ns", "source_max_ns"}
        if not isinstance(metadata, dict) or set(metadata) - fields:
            raise ValueError("invalid native segment metadata")
        result = dict(metadata)
        if type(result.get("record_count")) is not int or result["record_count"] < 0:
            raise ValueError("invalid native segment record count")
        for lower, upper in (("capture_min_ns", "capture_max_ns"),
                             ("source_min_ns", "source_max_ns")):
            if lower in result or upper in result:
                if (type(result.get(lower)) is not int or type(result.get(upper)) is not int or
                        not 0 <= result[lower] <= result[upper] < 2**64):
                    raise ValueError("invalid native segment time range")
        if not isinstance(dependencies, (tuple, list)) or any(
                not isinstance(item, str) or not item or len(item) > 256 for item in dependencies):
            raise ValueError("invalid native segment dependency list")
        return result

    def evict(self, sequence):
        """Remove a segment from its durable index before deleting the file."""
        final = self.committed.get(sequence)
        if final is None:
            return False
        manifest_path = self.root / "manifest.json"
        manifest = json.loads(manifest_path.read_bytes())
        entries = manifest.get("segments", [])
        filtered = [entry for entry in entries if entry.get("sequence") != sequence]
        if len(filtered) == len(entries):
            raise ValueError("native segment is absent from its committed manifest")
        manifest["segments"] = filtered
        manifest["evicted_segments"] = int(manifest.get("evicted_segments", 0)) + 1
        from services.mdf.session_probe import publish_manifest
        publish_manifest(self.root, manifest)
        size = final.stat().st_size
        final.unlink()
        plan = final.with_suffix(".plan.json")
        if plan.exists():
            plan.unlink()
        _sync_directory(self.root)
        self.committed.pop(sequence)
        self.committed_bytes -= size
        self.evicted_segments += 1
        return True


def manifest_prefix_hash(entries):
    return hashlib.sha256(json.dumps(entries, sort_keys=True).encode()).hexdigest()
