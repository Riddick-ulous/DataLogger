from __future__ import annotations

import json
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Mapping, Optional

MAGIC = 0xA5


class CommandId(IntEnum):
    GET_STATUS = 0x01
    START_LOGGING = 0x02
    STOP_LOGGING = 0x03
    SET_CAN_FILTER = 0x04
    READ_CAN_FRAME = 0x05


class ResponseCode(IntEnum):
    OK = 0x00
    ERROR = 0x01
    BUSY = 0x02


class ProtocolDecodeError(ValueError):
    """Raised when a packet does not match the placeholder SPI framing."""


@dataclass
class RequestPacket:
    command: CommandId
    payload: dict[str, Any]


@dataclass
class ResponsePacket:
    code: ResponseCode
    payload: dict[str, Any]
    message: str = ""


def encode_request(command: CommandId, payload: Optional[Mapping[str, Any]] = None) -> bytes:
    return _encode_packet(int(command), dict(payload or {}))


def decode_request(data: bytes) -> RequestPacket:
    packet_type, payload = _decode_packet(data)
    try:
        command = CommandId(packet_type)
    except ValueError as exc:
        raise ProtocolDecodeError("unknown command id %s" % packet_type) from exc
    return RequestPacket(command=command, payload=payload)


def encode_response(code: ResponseCode, payload: Optional[Mapping[str, Any]] = None, message: str = "") -> bytes:
    body = dict(payload or {})
    if message:
        body["message"] = message
    return _encode_packet(int(code), body)


def decode_response(data: bytes) -> ResponsePacket:
    packet_type, payload = _decode_packet(data)
    try:
        code = ResponseCode(packet_type)
    except ValueError as exc:
        raise ProtocolDecodeError("unknown response code %s" % packet_type) from exc
    message = str(payload.pop("message", ""))
    return ResponsePacket(code=code, payload=payload, message=message)


def _encode_packet(packet_type: int, payload: Mapping[str, Any]) -> bytes:
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    if len(payload_bytes) > 255:
        raise ValueError("payload too large for placeholder protocol")
    header = bytes([MAGIC, packet_type, len(payload_bytes)])
    packet = header + payload_bytes
    return packet + bytes([_crc(packet)])


def _decode_packet(data: bytes) -> tuple[int, dict[str, Any]]:
    if len(data) < 4:
        raise ProtocolDecodeError("packet too short")
    if data[0] != MAGIC:
        raise ProtocolDecodeError("invalid packet magic")
    payload_len = int(data[2])
    expected_len = 4 + payload_len
    if len(data) != expected_len:
        raise ProtocolDecodeError(
            "invalid packet length: header expects %s bytes, got %s" % (expected_len, len(data))
        )
    packet = data[:-1]
    expected_crc = data[-1]
    actual_crc = _crc(packet)
    if expected_crc != actual_crc:
        raise ProtocolDecodeError("CRC mismatch: expected %s, calculated %s" % (expected_crc, actual_crc))
    payload_bytes = data[3:-1]
    if not payload_bytes:
        return int(data[1]), {}
    payload = json.loads(payload_bytes.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ProtocolDecodeError("payload must decode to a JSON object")
    return int(data[1]), payload


def _crc(data: bytes) -> int:
    return sum(data) & 0xFF
