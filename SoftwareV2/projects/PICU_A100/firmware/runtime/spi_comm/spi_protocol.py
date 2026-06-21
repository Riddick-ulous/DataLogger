from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass
from enum import IntEnum
from typing import Any, Dict, Mapping, Optional

MAGIC = 0xA55A
PROTOCOL_VERSION = 1
HEADER_STRUCT = struct.Struct(">HBBBBIH")
CRC_STRUCT = struct.Struct(">I")
FLAG_RESPONSE = 0x80
FLAG_EVENT = 0x40
FLAG_STATUS_MASK = 0x0F


class SpiBusId(IntEnum):
    SPI0_CONTROL = 0
    SPI1_DATA = 1
    SPI2_SERVICE = 2


class CommandId(IntEnum):
    GET_STATUS = 0x01
    GET_PROTOCOL_VERSION = 0x02
    HEARTBEAT = 0x03
    START_LOGGING = 0x04
    STOP_LOGGING = 0x05
    SET_CAN_FILTER = 0x06
    READ_GPIO = 0x07
    WRITE_GPIO = 0x08
    READ_ADC = 0x09
    GET_ERROR_STATUS = 0x0A
    SET_TELEMETRY_CONFIG = 0x0B
    GET_CAN_STATUS = 0x0C
    APPLY_CAN_ROUTING_CONFIG = 0x0D
    GET_CAN_ROUTING_STATUS = 0x0E

    READ_CAN_RX_BATCH = 0x20
    WRITE_CAN_TX_BATCH = 0x21
    GET_DATA_QUEUE_STATUS = 0x22
    CLEAR_CAN_QUEUES = 0x23
    READ_TELEMETRY_BATCH = 0x24

    ENTER_BOOTLOADER = 0x40
    EXIT_BOOTLOADER = 0x41
    BOOT_GET_INFO = 0x42
    BOOT_FLASH_BEGIN = 0x43
    BOOT_FLASH_WRITE_CHUNK = 0x44
    BOOT_FLASH_VERIFY = 0x45
    BOOT_REBOOT_TO_APP = 0x46


class ResponseStatus(IntEnum):
    OK = 0
    ERROR = 1
    BUSY = 2
    WRONG_BUS = 3
    CRC_ERROR = 4
    INVALID_LENGTH = 5
    UNKNOWN_COMMAND = 6
    CAN_DISABLED = 7
    INVALID_CAN_ID = 8
    INVALID_DLC = 9
    INVALID_PAYLOAD_LENGTH = 10
    CAN_FD_DISABLED = 11
    CLASSIC_CAN_DISABLED = 12


COMMAND_BUS_MAP = {
    CommandId.GET_STATUS: SpiBusId.SPI0_CONTROL,
    CommandId.GET_PROTOCOL_VERSION: SpiBusId.SPI0_CONTROL,
    CommandId.HEARTBEAT: SpiBusId.SPI0_CONTROL,
    CommandId.START_LOGGING: SpiBusId.SPI0_CONTROL,
    CommandId.STOP_LOGGING: SpiBusId.SPI0_CONTROL,
    CommandId.SET_CAN_FILTER: SpiBusId.SPI0_CONTROL,
    CommandId.READ_GPIO: SpiBusId.SPI0_CONTROL,
    CommandId.WRITE_GPIO: SpiBusId.SPI0_CONTROL,
    CommandId.READ_ADC: SpiBusId.SPI0_CONTROL,
    CommandId.GET_ERROR_STATUS: SpiBusId.SPI0_CONTROL,
    CommandId.SET_TELEMETRY_CONFIG: SpiBusId.SPI0_CONTROL,
    CommandId.GET_CAN_STATUS: SpiBusId.SPI0_CONTROL,
    CommandId.APPLY_CAN_ROUTING_CONFIG: SpiBusId.SPI0_CONTROL,
    CommandId.GET_CAN_ROUTING_STATUS: SpiBusId.SPI0_CONTROL,
    CommandId.READ_CAN_RX_BATCH: SpiBusId.SPI1_DATA,
    CommandId.WRITE_CAN_TX_BATCH: SpiBusId.SPI1_DATA,
    CommandId.GET_DATA_QUEUE_STATUS: SpiBusId.SPI1_DATA,
    CommandId.CLEAR_CAN_QUEUES: SpiBusId.SPI1_DATA,
    CommandId.READ_TELEMETRY_BATCH: SpiBusId.SPI1_DATA,
    CommandId.ENTER_BOOTLOADER: SpiBusId.SPI2_SERVICE,
    CommandId.EXIT_BOOTLOADER: SpiBusId.SPI2_SERVICE,
    CommandId.BOOT_GET_INFO: SpiBusId.SPI2_SERVICE,
    CommandId.BOOT_FLASH_BEGIN: SpiBusId.SPI2_SERVICE,
    CommandId.BOOT_FLASH_WRITE_CHUNK: SpiBusId.SPI2_SERVICE,
    CommandId.BOOT_FLASH_VERIFY: SpiBusId.SPI2_SERVICE,
    CommandId.BOOT_REBOOT_TO_APP: SpiBusId.SPI2_SERVICE,
}


class SpiProtocolError(ValueError):
    """Base protocol decode/validation error."""


class SpiCrcError(SpiProtocolError):
    """Raised when the frame CRC does not match."""


class SpiUnknownCommandError(SpiProtocolError):
    """Raised when an unknown command ID is decoded."""


@dataclass
class SpiFrame:
    bus_id: SpiBusId
    command_id: CommandId
    flags: int = 0
    sequence_number: int = 0
    payload: bytes = b""
    protocol_version: int = PROTOCOL_VERSION
    response_status: Optional[ResponseStatus] = None

    @property
    def is_response(self) -> bool:
        return bool(self.flags & FLAG_RESPONSE)

    @property
    def payload_length(self) -> int:
        return len(self.payload)


def expected_bus_for_command(command_id: CommandId) -> SpiBusId:
    return COMMAND_BUS_MAP[command_id]


def validate_bus_for_command(bus_id: SpiBusId, command_id: CommandId) -> bool:
    return expected_bus_for_command(command_id) == bus_id


def encode_frame(frame: SpiFrame) -> bytes:
    payload = frame.payload or b""
    if len(payload) > 0xFFFF:
        raise ValueError("payload too large")
    flags = frame.flags
    if frame.response_status is not None:
        flags = (flags | FLAG_RESPONSE) & 0xF0 | (int(frame.response_status) & FLAG_STATUS_MASK)
    header = HEADER_STRUCT.pack(
        MAGIC,
        int(frame.protocol_version),
        int(frame.bus_id),
        int(frame.command_id),
        int(flags),
        int(frame.sequence_number),
        len(payload),
    )
    packet = header + payload
    crc = zlib.crc32(packet) & 0xFFFFFFFF
    return packet + CRC_STRUCT.pack(crc)


def decode_frame(data: bytes) -> SpiFrame:
    min_len = HEADER_STRUCT.size + CRC_STRUCT.size
    if len(data) < min_len:
        raise SpiProtocolError("frame too short")
    header = data[: HEADER_STRUCT.size]
    magic, version, bus_id, command_id, flags, sequence_number, payload_length = HEADER_STRUCT.unpack(header)
    if magic != MAGIC:
        raise SpiProtocolError("invalid magic")
    expected_len = HEADER_STRUCT.size + payload_length + CRC_STRUCT.size
    if len(data) != expected_len:
        raise SpiProtocolError("invalid length: expected %s bytes, got %s" % (expected_len, len(data)))
    if not validate_crc(data):
        raise SpiCrcError("CRC mismatch")
    try:
        bus = SpiBusId(bus_id)
    except ValueError as exc:
        raise SpiProtocolError("unknown SPI bus id %s" % bus_id) from exc
    try:
        command = CommandId(command_id)
    except ValueError as exc:
        raise SpiUnknownCommandError("unknown command id %s" % command_id) from exc
    payload = data[HEADER_STRUCT.size : HEADER_STRUCT.size + payload_length]
    response_status = None
    if flags & FLAG_RESPONSE:
        response_status = ResponseStatus(flags & FLAG_STATUS_MASK)
    return SpiFrame(
        bus_id=bus,
        command_id=command,
        flags=flags,
        sequence_number=sequence_number,
        payload=payload,
        protocol_version=version,
        response_status=response_status,
    )


def validate_crc(data: bytes) -> bool:
    if len(data) < HEADER_STRUCT.size + CRC_STRUCT.size:
        return False
    expected_crc = CRC_STRUCT.unpack(data[-CRC_STRUCT.size :])[0]
    actual_crc = zlib.crc32(data[:-CRC_STRUCT.size]) & 0xFFFFFFFF
    return expected_crc == actual_crc


def encode_payload(payload: Optional[Mapping[str, Any]] = None) -> bytes:
    return json.dumps(dict(payload or {}), separators=(",", ":")).encode("utf-8")


def decode_payload(payload: bytes) -> Dict[str, Any]:
    if not payload:
        return {}
    decoded = json.loads(payload.decode("utf-8"))
    if not isinstance(decoded, dict):
        raise SpiProtocolError("payload must decode to a JSON object")
    return decoded


def build_response(
    *,
    request: SpiFrame,
    status: ResponseStatus,
    payload: Optional[Mapping[str, Any]] = None,
) -> bytes:
    return encode_frame(
        SpiFrame(
            bus_id=request.bus_id,
            command_id=request.command_id,
            sequence_number=request.sequence_number,
            payload=encode_payload(payload),
            response_status=status,
        )
    )
