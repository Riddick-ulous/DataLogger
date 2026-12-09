"""Opt-in loopback adapter for the pinned, scoped XCPlite shared library."""
from ctypes import (CDLL, CFUNCTYPE, POINTER, c_bool, c_char_p, c_uint8,
                    c_uint16, c_uint32, memmove)
import json
import re
from threading import local

from services.standards.committed_measurement import Access

_EXTENSION = 0x80  # XCP_ADDR_EXT_APP in the pinned default XCPlite configuration
_READ = CFUNCTYPE(c_uint8, c_uint32, c_uint8, POINTER(c_uint8))
_CHECK = CFUNCTYPE(c_uint8, c_uint8, c_uint32, c_uint8)
_A2L_TYPES = {
    "u8": "UBYTE", "i8": "SBYTE", "u16": "UWORD", "i16": "SWORD",
    "u32": "ULONG", "i32": "SLONG", "u64": "A_UINT64", "i64": "A_INT64",
    "f32": "FLOAT32_IEEE", "f64": "FLOAT64_IEEE", "bool": "UBYTE",
}


def generated_a2l(mapping):
    """Emit the sole artifact admitted for upload by the host adapter."""
    manifest = json.loads(mapping.export())
    lines = ["ASAP2_VERSION 1 71", '/begin PROJECT VCLP "VCLP"',
             f'  /begin MODULE VCLP "{mapping.catalog_hash}"',
             "    /begin MOD_COMMON \"\" BYTE_ORDER MSB_LAST /end MOD_COMMON"]
    for entry in manifest["objects"]:
        kind = json.loads(entry["type_schema_json"])["kind"]
        name = entry["name"]
        if not entry["readable"] or kind not in _A2L_TYPES:
            continue
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_.]*", name, flags=re.ASCII):
            raise ValueError(f"unsupported A2L identifier: {name}")
        lines.extend((
            f'    /begin MEASUREMENT {name} "{entry["object_id"]}"',
            f'      {_A2L_TYPES[kind]} NO_COMPU_METHOD 0 0 -1E308 1E308',
            f'      ECU_ADDRESS 0x{entry["address"]:x}',
            f'      ECU_ADDRESS_EXTENSION {_EXTENSION}',
            '    /end MEASUREMENT',
        ))
    return ("\n".join(lines + ["  /end MODULE", "/end PROJECT"]) + "\n").encode("ascii")


class LoopbackReadOnly:
    """One isolated deployment/boot and one server lifecycle per process."""
    def __init__(self, library, mapping, measurement):
        self.lib = CDLL(str(library))
        self.mapping = mapping
        self.measurement = measurement
        self.generation = mapping.generation
        self.catalog_hash = mapping.catalog_hash
        self._active = False
        self._event_reader = local()
        # The scoped-only symbol is mandatory, so an upstream binary cannot
        # accidentally serve the unrestricted implementation.
        self.lib.VclpXcpInstallArtifact.argtypes = [POINTER(c_uint8), c_uint32]
        self.lib.VclpXcpInstallArtifact.restype = c_bool
        self.lib.XcpInit.argtypes = [c_char_p, c_char_p, c_uint8]
        self.lib.XcpInit.restype = c_bool
        self.lib.XcpEthServerInit.argtypes = [POINTER(c_uint8), c_uint16, c_bool, c_uint32]
        self.lib.XcpEthServerInit.restype = c_bool
        self.lib.XcpEthServerShutdown.restype = c_bool
        self.lib.ApplXcpRegisterReadCallback.argtypes = [_READ]
        self.lib.ApplXcpRegisterReadCallback.restype = None
        self.lib.ApplXcpRegisterCheckCallback.argtypes = [_CHECK]
        self.lib.ApplXcpRegisterCheckCallback.restype = None
        self.lib.XcpCreateEvent.argtypes = [c_char_p, c_uint32, c_uint8]
        self.lib.XcpCreateEvent.restype = c_uint16
        self.lib.XcpEvent.argtypes = [c_uint16]
        self.lib.XcpEvent.restype = None
        self._callback = _READ(self._read)
        self._check_callback = _CHECK(self._check)
        artifact = generated_a2l(mapping)
        self._artifact = (c_uint8 * len(artifact)).from_buffer_copy(artifact)

    def start(self, port):
        if not self.lib.XcpInit(b"VCLP", self.catalog_hash.encode("ascii"), 1):
            raise RuntimeError("XCPlite initialization failed")
        if not self.lib.VclpXcpInstallArtifact(self._artifact, len(self._artifact)):
            raise RuntimeError("XCPlite artifact admission failed")
        self.lib.ApplXcpRegisterReadCallback(self._callback)
        self.lib.ApplXcpRegisterCheckCallback(self._check_callback)
        self.event = self.lib.XcpCreateEvent(b"VCLP_COMMIT", 0, 0)
        if self.event == 0xffff:
            raise RuntimeError("XCPlite event admission failed")
        self._active = True
        if not self.lib.XcpEthServerInit((c_uint8 * 4)(127, 0, 0, 1), port, False, 65536):
            self._active = False
            raise RuntimeError("XCPlite loopback start failed")

    def emit_commit(self):
        """Send an event from the admitted immutable commit on the dispatch thread."""
        self._event_reader.read = self.measurement.pin_reader()
        try:
            self.lib.XcpEvent(self.event)
        finally:
            del self._event_reader.read

    def _check(self, extension, address, length):
        if not self._active:
            return 0x24
        try:
            self.measurement.admit(Access(extension, address, length),
                                   self.generation, self.catalog_hash)
        except (ValueError, PermissionError, LookupError):
            return 0x24
        return 0

    def _read(self, address, length, destination):
        if not self._active:
            return 0x24  # ERR_ACCESS_DENIED
        try:
            read = getattr(self._event_reader, "read", self.measurement.read)
            data = read(Access(_EXTENSION, address, length), self.generation, self.catalog_hash)
        except (ValueError, PermissionError, LookupError, OverflowError):
            return 0x24
        memmove(destination, data, len(data))
        return 0

    def close(self):
        self._active = False
        self.measurement.retire()
        self.lib.XcpEthServerShutdown()
