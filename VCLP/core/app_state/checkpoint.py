"""Single-owner, non-RT host checkpoint storage for an admitted state region."""

from hashlib import sha256
import json
import os
from threading import get_ident


class StateCheckpoint:
    def __init__(self, root, *, schema_digest, region_bytes):
        if (not isinstance(schema_digest, str) or len(schema_digest) != 64
                or any(c not in "0123456789abcdef" for c in schema_digest)
                or type(region_bytes) is not int or region_bytes <= 0):
            raise ValueError("invalid application state admission")
        root.mkdir(parents=True, exist_ok=True)
        self.root, self.schema, self.size = root, schema_digest, region_bytes
        self.owner = get_ident()

    def _check_owner(self):
        if get_ident() != self.owner:
            raise RuntimeError("checkpoint storage requires its control owner")

    def _entries(self):
        try:
            return json.loads((self.root / "checkpoint.json").read_bytes())
        except FileNotFoundError:
            return {"active": None, "previous_good": None}

    def _store(self, name, data):
        pending = self.root / (name + ".tmp")
        with pending.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(self.root / name)
        directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)

    def stage(self, payload):
        self._check_owner()
        if not isinstance(payload, bytes) or len(payload) != self.size:
            raise ValueError("checkpoint differs from admitted region size")
        digest = sha256(payload).hexdigest()
        self._store("staged", self.schema.encode("ascii") + payload)
        return digest

    def _verify(self, name, digest):
        with (self.root / name).open("rb") as stream:
            payload = stream.read(self.size + 1)
        if len(payload) != self.size or sha256(payload).hexdigest() != digest:
            raise ValueError("state checkpoint verification failed")
        return payload

    def commit(self, digest):
        self._check_owner()
        with (self.root / "staged").open("rb") as stream:
            schema = stream.read(64)
            payload = stream.read(self.size + 1)
        if schema != self.schema.encode("ascii"):
            raise ValueError("incompatible staged application state schema")
        if len(payload) != self.size or sha256(payload).hexdigest() != digest:
            raise ValueError("staged checkpoint verification failed")
        entries = self._entries()
        # The third slot leaves both referenced snapshots untouched until
        # the pointer update has reached its durability boundary.
        used = {entry["slot"] for entry in entries.values() if entry is not None}
        slot, = sorted({0, 1, 2} - used)[:1]
        self._store(f"region-{slot}", payload)
        new = {"slot": slot, "schema": self.schema, "digest": digest}
        self._store("checkpoint.json", json.dumps({"active": new,
                                                  "previous_good": entries["active"]}).encode())

    def restore(self, *, previous_good=False):
        self._check_owner()
        entry = self._entries()["previous_good" if previous_good else "active"]
        if entry is None:
            raise LookupError("no committed state checkpoint")
        if entry.get("schema") != self.schema:
            raise ValueError("incompatible application state schema")
        if type(entry.get("slot")) is not int or not 0 <= entry["slot"] <= 2:
            raise ValueError("invalid checkpoint slot")
        return self._verify(f"region-{entry['slot']}", entry["digest"])
