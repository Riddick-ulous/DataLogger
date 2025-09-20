from __future__ import annotations

import struct
from pathlib import Path

from datalogger.config import ChannelDefinition, LogConfiguration
from datalogger.metadata import MetadataTable
from datalogger.storage.log_format import (
    FRAME_HEADER_STRUCT,
    LOG_MAGIC,
    LOG_VERSION,
    _crc32,
)
from datalogger.storage.log_writer import BinaryLogWriter


def build_metadata() -> MetadataTable:
    config = LogConfiguration(
        base_name="demo",
        channels=[
            ChannelDefinition(1, "a", 100, 4, 1.0, 0.0, device="stm", address="0x1000"),
            ChannelDefinition(2, "b", 10, 2, 0.5, 1.0, device="pi", address="0x2000"),
        ],
    )
    return MetadataTable.from_log_configuration(config)


def _parse_descriptor(raw: bytes) -> tuple[dict, int]:
    offset = 0
    channel_id = int.from_bytes(raw[offset:offset + 2], "little")
    offset += 2
    storage_bytes = raw[offset]
    offset += 1
    rate_hz = int.from_bytes(raw[offset:offset + 2], "little")
    offset += 2
    gain = struct.unpack_from("<f", raw, offset)[0]
    offset += 4
    offset_value = struct.unpack_from("<f", raw, offset)[0]
    offset += 4
    writable = bool(raw[offset])
    offset += 1
    name_len = raw[offset]
    offset += 1
    name = raw[offset:offset + name_len].decode("utf-8")
    offset += name_len
    unit_len = raw[offset]
    offset += 1
    unit = raw[offset:offset + unit_len].decode("utf-8") if unit_len else None
    offset += unit_len
    descriptor = {
        "channel_id": channel_id,
        "storage_bytes": storage_bytes,
        "rate_hz": rate_hz,
        "gain": gain,
        "offset": offset_value,
        "writable": writable,
        "name": name,
        "unit": unit,
    }
    return descriptor, offset


def _split_header_frames(data: bytes, payload_lengths: list[int]) -> tuple[bytes, bytes]:
    frames_length = sum(FRAME_HEADER_STRUCT.size + length + 4 for length in payload_lengths)
    return data[:-frames_length], data[-frames_length:]


def test_writer_header_and_frame_structure(tmp_path: Path) -> None:
    metadata = build_metadata()
    writer = BinaryLogWriter(metadata, tmp_path, "demo")
    expected_session = writer._session_id  # type: ignore[attr-defined]
    expected_start_ns = writer._start_ns  # type: ignore[attr-defined]

    path = writer.open()
    payload = b"\xAA\xBB\xCC\xDD"
    writer.write_frame(payload)
    writer.close()

    raw = path.read_bytes()
    header, frame_section = _split_header_frames(raw, [len(payload)])

    assert raw[:4] == LOG_MAGIC
    assert raw[4] == LOG_VERSION
    var_count = raw[5]
    assert var_count == len(metadata.variables)
    assert int.from_bytes(raw[6:10], "little") == expected_session
    assert int.from_bytes(raw[10:18], "little") == expected_start_ns
    assert int.from_bytes(raw[18:22], "little") == metadata.crc32()

    descriptor_bytes = header[22:-4]
    offset = 0
    descriptors = []
    for _ in range(var_count):
        desc, consumed = _parse_descriptor(descriptor_bytes[offset:])
        descriptors.append(desc)
        offset += consumed
    assert descriptors[0]["channel_id"] == 1
    assert descriptors[0]["name"] == "stm.ch1"
    assert descriptors[1]["channel_id"] == 2
    assert descriptors[1]["storage_bytes"] == 2

    header_crc = int.from_bytes(header[-4:], "little")
    assert header_crc == _crc32(header[:-4])

    frame_header = frame_section[:FRAME_HEADER_STRUCT.size]
    frame_index, monotonic_ns, payload_len = FRAME_HEADER_STRUCT.unpack(frame_header)
    assert frame_index == 0
    assert payload_len == len(payload)
    assert monotonic_ns >= expected_start_ns
    body = frame_section[FRAME_HEADER_STRUCT.size:FRAME_HEADER_STRUCT.size + payload_len]
    assert body == payload
    frame_crc = int.from_bytes(frame_section[FRAME_HEADER_STRUCT.size + payload_len:], "little")
    assert frame_crc == _crc32(frame_header + body)


def test_writer_context_manager_multiple_frames(tmp_path: Path) -> None:
    metadata = build_metadata()
    payloads = [b"\x01", b"\x02\x03", b"\x04\x05\x06"]

    with BinaryLogWriter(metadata, tmp_path, "demo") as writer:
        for chunk in payloads:
            writer.write_frame(chunk)
        log_path = writer.current_path

    assert log_path is not None
    raw = log_path.read_bytes()
    header, frames = _split_header_frames(raw, [len(p) for p in payloads])
    assert header[:4] == LOG_MAGIC

    offset = 0
    for index, payload in enumerate(payloads):
        start = offset
        end = offset + FRAME_HEADER_STRUCT.size
        frame_header = frames[start:end]
        frame_index, _, payload_len = FRAME_HEADER_STRUCT.unpack(frame_header)
        assert frame_index == index
        assert payload_len == len(payload)
        payload_start = end
        payload_end = payload_start + payload_len
        body = frames[payload_start:payload_end]
        assert body == payload
        crc = int.from_bytes(frames[payload_end:payload_end + 4], "little")
        assert crc == _crc32(frame_header + body)
        offset += FRAME_HEADER_STRUCT.size + payload_len + 4

    # ensure we consumed the whole frame section
    assert offset == len(frames)

