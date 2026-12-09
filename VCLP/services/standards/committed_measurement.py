"""Catalog-gated data plane shared by future scalar and DAQ transports.

The caller supplies complete local commits. This module has no network
listener and never exposes a memory address.
"""
from dataclasses import dataclass
import json
from itertools import islice

_WIDTHS = {"u8": 1, "i8": 1, "bool": 1, "u16": 2, "i16": 2,
           "u32": 4, "i32": 4, "f32": 4, "u64": 8, "i64": 8, "f64": 8}
_TYPE_IDS = dict(zip(("u8", "i8", "u16", "i16", "u32", "i32", "u64", "i64",
                      "f32", "f64", "bool"), range(1, 12)))


@dataclass(frozen=True)
class Access:
    extension: int
    address: int
    length: int


class CommittedMeasurement:
    def __init__(self, mapping, generation, catalog_hash, *, extension, boot, capacity=256):
        if mapping.generation != generation or mapping.catalog_hash != catalog_hash:
            raise ValueError("deployment mapping mismatch")
        if type(extension) is not int or not 0 <= extension <= 255 or len(boot) != 16:
            raise ValueError("invalid admitted extension or boot")
        if type(capacity) is not int or capacity < 1:
            raise ValueError("invalid admitted sample capacity")
        self._capacity = capacity
        self._mapping = mapping
        self._generation = generation
        self._hash = catalog_hash
        self._extension = extension
        self._boot = bytes(boot)
        self._snapshot = None
        self._last_identity = None
        self._retired = False

    def publish(self, observations):
        if self._retired:
            raise PermissionError("measurement boot is retired")
        batch = tuple(islice(observations, self._capacity + 1))
        if not batch or len(batch) > self._capacity:
            raise ValueError("measurement commit outside admitted bounds")
        first = batch[0]
        identity = (first.boot, first.node, first.core, first.task, first.commit)
        old_identity = self._last_identity
        if old_identity is not None:
            delta = (first.commit - old_identity[-1]) % (1 << 64)
            if identity[:-1] != old_identity[:-1] or not 0 < delta < (1 << 63):
                raise ValueError("stale or foreign commit")
        staged = {}
        for row in batch:
            if ((row.boot, row.node, row.core, row.task, row.commit) != identity or
                    row.boot != self._boot or row.generation != self._generation or
                    row.slot in staged):
                raise ValueError("mixed or stale measurement commit")
            staged[row.slot] = (int(row.type), int(row.quality), int(row.bits))
        self._snapshot = identity, staged
        self._last_identity = identity

    def invalidate(self):
        self._snapshot = None

    def retire(self):
        """Revoke this boot permanently when the source shuts down."""
        self.invalidate()
        self._retired = True

    def _resolve(self, access, generation, catalog_hash):
        if access.extension != self._extension or type(access.extension) is not int:
            raise PermissionError("unsupported address extension")
        if (type(access.address) is not int or not 1 <= access.address <= 0xffffffff or
                type(access.length) is not int or not 1 <= access.length <= 8 or
                access.address > 0xffffffff - access.length + 1):
            raise ValueError("invalid measurement range")
        try:
            entry = self._mapping.resolve(access.address, generation, catalog_hash)
        except KeyError as error:
            raise PermissionError("address is outside the measurement Catalog") from error
        kind = json.loads(entry.type_schema_json).get("kind")
        if access.length != _WIDTHS.get(kind):
            raise PermissionError("only a complete scalar at its exact Catalog address is readable")
        return access.address - 1, _TYPE_IDS[kind]

    def admit(self, access, generation, catalog_hash):
        if self._retired:
            raise PermissionError("measurement boot is retired")
        self._resolve(access, generation, catalog_hash)

    def pin_reader(self):
        """Pin the exact immutable commit for one DTO emission."""
        snapshot = self._snapshot
        def read(access, generation, catalog_hash):
            if self._retired or self._snapshot is None:
                raise LookupError("measurement baseline unavailable")
            return self._sample(snapshot, (access,), generation, catalog_hash)[1][0]
        return read

    def read(self, access, generation, catalog_hash):
        return self.sample((access,), generation, catalog_hash)[1][0]

    def sample(self, accesses, generation, catalog_hash):
        return self._sample(self._snapshot, accesses, generation, catalog_hash)

    def _sample(self, snapshot, accesses, generation, catalog_hash):
        accesses = tuple(islice(accesses, self._capacity + 1))
        if len(accesses) > self._capacity:
            raise ValueError("measurement list exceeds admission")
        bindings = [self._resolve(access, generation, catalog_hash) for access in accesses]
        if not bindings or snapshot is None:
            raise LookupError("measurement baseline unavailable")
        identity, rows = snapshot
        result = []
        for access, (slot, expected_type) in zip(accesses, bindings, strict=True):
            row = rows.get(slot)
            if row is None:
                raise LookupError("scalar unavailable in this commit")
            type_id, quality, bits = row
            if (type_id != expected_type or not quality & 1 or quality & 2 or
                    bits < 0 or bits >= 1 << (8 * access.length)):
                raise LookupError("scalar unavailable in this commit")
            result.append(bits.to_bytes(access.length, "little"))
        return identity, tuple(result)
