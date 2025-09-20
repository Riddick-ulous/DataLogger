from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterable

from ..metadata import MetadataTable, VariableDescriptor

LOG_MAGIC = b"DLG1"
LOG_VERSION = 1
FRAME_HEADER_STRUCT = struct.Struct("<QQH")  # frame_index, monotonic_ns, payload_length


@dataclass
class Frame:
    index: int
    monotonic_ns: int
    payload: bytes


def build_header(metadata: MetadataTable, session_id: int, start_monotonic_ns: int) -> bytes:
    variables = metadata.variables
    header = bytearray()
    header.extend(LOG_MAGIC)
    header.extend(struct.pack("<B", LOG_VERSION))
    header.extend(struct.pack("<B", len(variables)))
    header.extend(struct.pack("<I", session_id))
    header.extend(struct.pack("<Q", start_monotonic_ns))
    header.extend(struct.pack("<I", metadata.crc32()))
    for descriptor in variables:
        header.extend(_pack_descriptor(descriptor))
    header.extend(struct.pack("<I", _crc32(header)))
    return bytes(header)


def pack_frame(frame: Frame) -> bytes:
    header = FRAME_HEADER_STRUCT.pack(frame.index, frame.monotonic_ns, len(frame.payload))
    crc = _crc32(header + frame.payload)
    return header + frame.payload + struct.pack("<I", crc)


def _pack_descriptor(descriptor: VariableDescriptor) -> bytes:
    name_bytes = descriptor.identifier.encode("utf-8")
    unit_bytes = descriptor.unit.encode("utf-8") if descriptor.unit else b""
    packed = bytearray()
    packed.extend(struct.pack("<H", descriptor.numeric_id))
    packed.extend(struct.pack("<B", descriptor.storage_bytes))
    packed.extend(struct.pack("<H", descriptor.rate_hz))
    packed.extend(struct.pack("<f", descriptor.gain))
    packed.extend(struct.pack("<f", descriptor.offset))
    packed.extend(struct.pack("<B", 1 if descriptor.writable else 0))
    packed.extend(struct.pack("<B", len(name_bytes)))
    packed.extend(name_bytes)
    packed.extend(struct.pack("<B", len(unit_bytes)))
    packed.extend(unit_bytes)
    return bytes(packed)


def _crc32(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            mask = -(crc & 1)
            crc = (crc >> 1) ^ (0xEDB88320 & mask)
    return crc ^ 0xFFFFFFFF
