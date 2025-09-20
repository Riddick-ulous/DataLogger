from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterable

from ..metadata import MetadataTable, VariableDescriptor

LOG_MAGIC = b"DLG1"
LOG_VERSION = 1
FRAME_HEADER_STRUCT = struct.Struct("<QQH")  # frame_index, monotonic_ns, payload_length

@dataclass
class ParsedDescriptor:
    numeric_id: int
    storage_bytes: int
    rate_hz: int
    gain: float
    offset: float
    writable: bool
    name: str
    unit: str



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

def parse_header(data: bytes) -> tuple[list[ParsedDescriptor], dict, int]:
    offset = 0
    if data[offset:offset + 4] != LOG_MAGIC:
        raise ValueError("not a DLG file")
    offset += 4

    version = data[offset]
    offset += 1
    if version != LOG_VERSION:
        raise ValueError(f"unsupported log version {version}")

    var_count = data[offset]
    offset += 1

    session_id = int.from_bytes(data[offset:offset + 4], "little")
    offset += 4
    start_ns = int.from_bytes(data[offset:offset + 8], "little")
    offset += 8
    metadata_crc = int.from_bytes(data[offset:offset + 4], "little")
    offset += 4

    descriptors: list[ParsedDescriptor] = []
    for _ in range(var_count):
        numeric_id = int.from_bytes(data[offset:offset + 2], "little")
        offset += 2
        storage_bytes = data[offset]
        offset += 1
        rate_hz = int.from_bytes(data[offset:offset + 2], "little")
        offset += 2
        gain = struct.unpack_from("<f", data, offset)[0]
        offset += 4
        offset_value = struct.unpack_from("<f", data, offset)[0]
        offset += 4
        writable = bool(data[offset])
        offset += 1
        name_len = data[offset]
        offset += 1
        name = data[offset:offset + name_len].decode("utf-8")
        offset += name_len
        unit_len = data[offset]
        offset += 1
        unit = data[offset:offset + unit_len].decode("utf-8") if unit_len else ""
        offset += unit_len

        descriptors.append(
            ParsedDescriptor(
                numeric_id=numeric_id,
                storage_bytes=storage_bytes,
                rate_hz=rate_hz,
                gain=gain,
                offset=offset_value,
                writable=writable,
                name=name,
                unit=unit,
            )
        )

    header_crc = int.from_bytes(data[offset:offset + 4], "little")
    offset += 4

    info = {
        "version": version,
        "var_count": var_count,
        "session_id": session_id,
        "start_ns": start_ns,
        "metadata_crc": metadata_crc,
        "header_crc": header_crc,
    }
    return descriptors, info, offset


def iter_frames(data: bytes, offset: int):
    while offset < len(data):
        index, monotonic_ns, payload_len = FRAME_HEADER_STRUCT.unpack_from(data, offset)
        offset += FRAME_HEADER_STRUCT.size
        payload = data[offset:offset + payload_len]
        offset += payload_len
        frame_crc = int.from_bytes(data[offset:offset + 4], "little")
        offset += 4
        yield index, monotonic_ns, payload, frame_crc

