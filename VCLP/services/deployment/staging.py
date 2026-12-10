"""ICD-09 resumable content transfer for admitted host bundle components."""
import hashlib
import os
import re
from threading import Lock


class ComponentStaging:
    """One local service owner for a trusted staging root.

    The caller admits manifest sizes before generating this component list.
    Only fully verified immutable objects are exposed to deployment admission.
    """

    def __init__(self, root, components, *, chunk_limit=1024 * 1024):
        if type(chunk_limit) is not int or chunk_limit < 1:
            raise ValueError("invalid upload bound")
        self.components = dict(components)
        for digest, size in self.components.items():
            if (not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                    or type(size) is not int or size < 1):
                raise ValueError("invalid component admission")
        root.mkdir(parents=True, exist_ok=True)
        self.root, self.chunk_limit = root, chunk_limit
        self.lock = Lock()

    def _paths(self, digest):
        if digest not in self.components:
            raise ValueError("component is outside the admitted manifest")
        return self.root / (digest + ".partial"), self.root / digest

    def _sync_directory(self):
        descriptor = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def upload_chunk(self, digest, offset, data):
        pending, verified = self._paths(digest)
        if (type(offset) is not int or offset < 0 or not isinstance(data, bytes)
                or not 1 <= len(data) <= self.chunk_limit
                or offset + len(data) > self.components[digest]):
            raise ValueError("component chunk outside upload bounds")
        with self.lock:
            if verified.exists():
                with verified.open("rb") as source:
                    source.seek(offset)
                    if source.read(len(data)) != data:
                        raise ValueError("chunk conflicts with verified component")
                return self.components[digest]
            with pending.open("a+b") as output:
                size = output.tell()
                if offset > size:
                    raise ValueError("component chunk leaves a gap")
                if offset < size:
                    output.seek(offset)
                    if offset + len(data) > size or output.read(len(data)) != data:
                        raise ValueError("component chunk conflicts with stored bytes")
                    return size
                output.write(data)
                output.flush()
                os.fsync(output.fileno())
            if offset == 0:
                self._sync_directory()
            return offset + len(data)

    def status(self, digest):
        pending, verified = self._paths(digest)
        with self.lock:
            for path, state in ((verified, "VERIFIED"), (pending, "STAGED")):
                try:
                    size = path.stat().st_size
                except FileNotFoundError:
                    continue
                return {"state": state, "received": size, "expected": self.components[digest]}
            return {"state": "MISSING", "received": 0, "expected": self.components[digest]}

    def verify_component(self, digest):
        pending, verified = self._paths(digest)
        with self.lock:
            existing = verified.exists()
            candidate = verified if existing else pending
            with candidate.open("rb") as source:
                if os.fstat(source.fileno()).st_size != self.components[digest]:
                    raise ValueError("incomplete component")
                matches = hashlib.file_digest(source, "sha256").hexdigest() == digest
            if not matches:
                if not existing:
                    pending.unlink()
                    self._sync_directory()
                raise ValueError("component hash mismatch")
            if not existing:
                pending.replace(verified)
                self._sync_directory()
            return verified
