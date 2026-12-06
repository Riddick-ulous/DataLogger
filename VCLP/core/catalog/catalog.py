"""Host catalog prototype. Deployment handles are local to one catalog generation."""

from dataclasses import dataclass
import hashlib
import json
from uuid import UUID

from contracts.catalog.model import validate_objects

MAX_SLOTS = 65_536


@dataclass(frozen=True)
class Handle:
    generation: int
    index: int


def canonical_bytes(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def dbc_source_key(bus, extended, can_id, message, signal, mux=None):
    """Preserve message and mux context even when display names coincide."""
    if type(extended) is not bool or type(can_id) is not int:
        raise ValueError("invalid CAN identifier")
    if not 0 <= can_id <= (0x1FFFFFFF if extended else 0x7FF):
        raise ValueError("CAN identifier out of range")
    if not all(isinstance(part, str) and part for part in (bus, message, signal)):
        raise ValueError("bus, message and signal required")
    if mux is not None and (type(mux) is not int or mux < 0):
        raise ValueError("mux must be a nonnegative integer")
    return "dbc:" + canonical_bytes([bus, extended, can_id, message, signal, mux]).decode("utf-8")


def normalize(descriptor):
    obj = dict(descriptor)
    obj["object_id"] = str(UUID(obj["object_id"]))
    for key in ("aliases", "capabilities"):
        obj[key] = sorted(obj.get(key, []))
    obj.setdefault("timing", {})
    return obj


class Catalog:
    def __init__(self, descriptors, units, generation):
        if type(generation) is not int or generation < 0:
            raise ValueError("expected nonnegative catalog generation")
        if len(descriptors) > MAX_SLOTS:
            raise ValueError(f"catalog exceeds {MAX_SLOTS} slots")
        validate_objects(descriptors, units)
        ordered = sorted((normalize(obj) for obj in descriptors), key=lambda obj: obj["object_id"])
        self._indices = {obj["object_id"]: index for index, obj in enumerate(ordered)}
        self._records = tuple(canonical_bytes(obj) for obj in ordered)
        self._generation = generation
        self._manifest = canonical_bytes({"schema_version": 1, "objects": ordered, "units": units})
        self._sha256 = hashlib.sha256(self._manifest).hexdigest()

    @property
    def sha256(self):
        return self._sha256

    def export(self):
        return self._manifest

    @classmethod
    def load(cls, data, generation):
        manifest = json.loads(data)
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
            raise ValueError("expected host catalog schema version 1")
        if not isinstance(manifest.get("objects"), list) or not isinstance(manifest.get("units"), dict):
            raise ValueError("catalog objects and unit registry required")
        return cls(manifest["objects"], manifest["units"], generation)

    def handle(self, identity):
        return Handle(self._generation, self._indices[str(UUID(str(identity)))])

    def resolve(self, handle):
        if handle.generation != self._generation:
            raise ValueError("stale catalog handle")
        if type(handle.index) is not int or not 0 <= handle.index < len(self._records):
            raise ValueError("invalid catalog index")
        return json.loads(self._records[handle.index])

    def merge(self, declarations, generation):
        """Join exact declarations by UUID/source and reject conflicting definitions."""
        if type(generation) is not int or generation <= self._generation:
            raise ValueError("catalog generation must increase")
        manifest = json.loads(self._manifest)
        units = manifest["units"]
        objects = manifest["objects"]
        by_id = {obj["object_id"]: obj for obj in objects}
        by_source = {obj["source_key"]: obj for obj in objects}
        for declaration in declarations:
            validate_objects([declaration], units)
            obj = normalize(declaration)
            by_id_match = by_id.get(obj["object_id"])
            by_source_match = by_source.get(obj["source_key"])
            if by_id_match is not None or by_source_match is not None:
                if by_id_match is None or by_id_match is not by_source_match or canonical_bytes(by_id_match) != canonical_bytes(obj):
                    raise ValueError(f"conflicting catalog declaration for {obj['object_id']}")
                continue
            by_id[obj["object_id"]] = by_source[obj["source_key"]] = obj
            objects.append(obj)
        return Catalog(objects, units, generation)
