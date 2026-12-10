"""ICD-07 immutable Catalog-bound datasets and read-only local history."""
from bisect import bisect_right
from dataclasses import dataclass
import hashlib
import json
from struct import pack, unpack

from contracts.catalog.model import validate_value
from core.catalog.catalog import canonical_bytes


def _normalize(schema, value):
    kind = schema["kind"]
    if kind == "f32":
        return unpack("<f", pack("<f", value))[0]
    if kind == "f64":
        return float(value)
    if kind == "array":
        def array(dimensions, items):
            if len(dimensions) == 1:
                return [_normalize(schema["element"], item) for item in items]
            return [array(dimensions[1:], row) for row in items]
        return array(schema["dimensions"], value)
    if kind == "struct":
        return {field["name"]: _normalize(field["type"], value[field["name"]])
                for field in schema["fields"]}
    if kind == "bytes":
        raise ValueError("binary values need a Catalog dataset encoding")
    return value


def _parameter(catalog, identity, value):
    try:
        descriptor = catalog.resolve(catalog.handle(identity))
    except (ValueError, KeyError) as err:
        raise ValueError(f"unknown parameter identity: {identity}") from err
    kind = descriptor["kind"]
    if kind not in ("parameter", "curve", "map") or "calibratable" not in descriptor["capabilities"]:
        raise ValueError(f"object is not a calibratable parameter: {identity}")
    validate_value(descriptor["type"], value)
    value = _normalize(descriptor["type"], value)
    if kind in ("curve", "map"):
        axes = ("x", "y") if kind == "map" else ("x",)
        if not isinstance(value, dict) or set(value) != {*axes, "values"}:
            raise ValueError("axis fields and values must have one declared Catalog schema")
        for axis in axes:
            items = value[axis]
            if (not isinstance(items, list) or not items or
                    any(type(item) not in (int, float) for item in items) or
                    any(not lhs < rhs for lhs, rhs in zip(items, items[1:]))):
                raise ValueError("axis must be numeric and strictly increasing")
        samples = value["values"]
        if (not isinstance(samples, list) or len(samples) != len(value["x"]) or
                (kind == "map" and any(not isinstance(row, list) or len(row) != len(value["y"])
                                       for row in samples))):
            raise ValueError("table dimensions differ from the associated axes")
    return descriptor["object_id"], value


@dataclass(frozen=True)
class Dataset:
    """Canonical serialized bytes carry the Catalog hash as their schema ID."""
    serialized: bytes

    @classmethod
    def create(cls, catalog, parameters):
        values = {}
        for identity, value in parameters.items():
            key, normalized = _parameter(catalog, identity, value)
            if key in values:
                raise ValueError("duplicate parameter identity")
            values[key] = normalized
        return cls(canonical_bytes({"schema": 1, "catalog_sha256": catalog.sha256,
                                    "parameters": values}))

    @classmethod
    def load(cls, catalog, serialized, expected_id):
        if not isinstance(serialized, bytes) or hashlib.sha256(serialized).hexdigest() != expected_id:
            raise ValueError("dataset checksum mismatch")
        try:
            envelope = json.loads(serialized)
        except (ValueError, UnicodeError) as err:
            raise ValueError("invalid dataset payload") from err
        if (not isinstance(envelope, dict) or envelope.get("schema") != 1 or
                envelope.get("catalog_sha256") != catalog.sha256 or
                not isinstance(envelope.get("parameters"), dict)):
            raise ValueError("dataset schema or Catalog mismatch")
        revision = cls.create(catalog, envelope["parameters"])
        if revision.serialized != serialized:
            raise ValueError("dataset payload is not canonical")
        return revision

    @property
    def identity(self):
        return hashlib.sha256(self.serialized).hexdigest()

    @property
    def catalog_hash(self):
        return json.loads(self.serialized)["catalog_sha256"]

    def read(self, identity):
        # Return a fresh decoded value, never a writable view into a revision.
        return json.loads(self.serialized)["parameters"][str(identity)]

    def compare(self, other):
        if self.catalog_hash != other.catalog_hash:
            raise ValueError("incompatible Catalog schemas")
        before = json.loads(self.serialized)["parameters"]
        after = json.loads(other.serialized)["parameters"]
        return {key: (before.get(key), after.get(key)) for key in sorted(before.keys() | after.keys())
                if (key not in before or key not in after or
                    canonical_bytes(before[key]) != canonical_bytes(after[key]))}


class CheckpointHistory:
    """Reconstruct local read-only snapshots from verified session checkpoints."""
    def __init__(self, catalog, checkpoints, objects):
        self._times, self._datasets = [], []
        verified = {}
        for time_ns, identity in checkpoints:
            if type(time_ns) is not int or time_ns < 0 or (self._times and time_ns <= self._times[-1]):
                raise ValueError("dataset checkpoints are not strictly ordered")
            if identity not in verified:
                try:
                    serialized = objects[identity]
                except KeyError as err:
                    raise ValueError(f"dataset checkpoint is missing: {identity}") from err
                verified[identity] = Dataset.load(catalog, serialized, identity)
            self._times.append(time_ns)
            self._datasets.append(verified[identity])

    def at(self, time_ns):
        if type(time_ns) is not int:
            raise ValueError("expected local time in integer nanoseconds")
        position = bisect_right(self._times, time_ns)
        if not position:
            raise LookupError("no prior dataset checkpoint")
        return self._datasets[position - 1]


def merge(catalog, base, left, right):
    """Three-way merge by complete object. Return conflicts without a candidate."""
    if any(item.catalog_hash != catalog.sha256 for item in (base, left, right)):
        raise ValueError("incompatible Catalog schemas")
    base_values, left_values, right_values = (
        json.loads(item.serialized)["parameters"] for item in (base, left, right))
    absent = object()
    result, conflicts = {}, []
    for key in sorted(base_values.keys() | left_values.keys() | right_values.keys()):
        old, a, b = [item.get(key, absent) for item in (base_values, left_values, right_values)]
        def equal(first, second):
            if first is absent or second is absent:
                return first is second
            return canonical_bytes(first) == canonical_bytes(second)
        if equal(a, b) or equal(b, old):
            chosen = a
        elif equal(a, old):
            chosen = b
        else:
            conflicts.append(key)
            continue
        if chosen is not absent:
            result[key] = chosen
    return (None if conflicts else Dataset.create(catalog, result)), tuple(conflicts)


def checkpoints_from_events(payloads, *, group=None):
    """Extract checkpoints from already integrity-verified local Core V1 events."""
    from core.diagnostics.events import RECORD

    result = []
    for data in payloads:
        version, quality, kind, flags, _, _, _, source_ns, _, _, _, _, _, count, _, subject, artifact, *_ = RECORD.unpack(data)
        if version != 1:
            raise ValueError("unsupported event serialization")
        if kind != 16 or (group is not None and subject != group.bytes):
            continue
        if flags & 7 != 5 or quality & 9 != 1 or count != 1 or not any(artifact):
            raise ValueError("invalid or untimed dataset checkpoint")
        result.append((source_ns, artifact.hex()))
    return tuple(result)
