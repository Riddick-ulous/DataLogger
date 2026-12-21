"""Host candidate for generation-bound XCP virtual addresses.

No remote pointer or raw memory access is exposed. Catalog is authoritative.
"""

from dataclasses import dataclass
import hashlib
import json

from core.catalog.catalog import Catalog


@dataclass(frozen=True)
class XcpObject:
    address: int
    object_id: str
    name: str
    type_schema_json: str
    readable: bool
    writable: bool


class XcpAddressMap:
    def __init__(self, catalog: Catalog, generation: int, *, measurement_ids=None):
        if type(generation) is not int or generation < 0:
            raise ValueError("invalid catalog generation")
        self.catalog_hash = catalog.sha256
        self.generation = generation
        self._objects = {}
        selected = frozenset(measurement_ids) if measurement_ids is not None else None
        for descriptor in json.loads(catalog.export())["objects"]:
            handle = catalog.handle(descriptor["object_id"])
            if handle.generation != generation:
                raise ValueError("catalog generation mismatch")
            capabilities = set(descriptor.get("capabilities", []))
            readable = "measurable" in capabilities and (selected is None or descriptor["object_id"] in selected)
            writable = "calibratable" in capabilities
            if readable or writable:
                address = handle.index + 1  # zero is never a valid mapped object
                self._objects[address] = XcpObject(address, descriptor["object_id"],
                                                    descriptor["name"],
                                                    json.dumps(descriptor["type"], sort_keys=True),
                                                    readable, writable)

    def export(self) -> bytes:
        """Derived, deterministic PoC input for A2L generation, never a catalog."""
        entries = [self._objects[address].__dict__ for address in sorted(self._objects)]
        return json.dumps({"schema_version": 1, "catalog_sha256": self.catalog_hash,
                           "generation": self.generation, "objects": entries},
                          sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.export()).hexdigest()

    def resolve(self, address: int, generation: int, catalog_hash: str,
                *, write: bool = False) -> XcpObject:
        if generation != self.generation:
            raise ValueError("stale catalog generation")
        if catalog_hash != self.catalog_hash:
            raise ValueError("catalog hash mismatch")
        if type(address) is not int or address not in self._objects:
            raise KeyError("unmapped XCP virtual address")
        entry = self._objects[address]
        if write and not entry.writable:
            raise PermissionError("catalog does not grant calibration capability")
        if not write and not entry.readable:
            raise PermissionError("catalog does not grant measurement capability")
        return entry
