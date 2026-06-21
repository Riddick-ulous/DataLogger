from __future__ import annotations

import struct
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional


CLASSIC_CAN_MAX_ID = 0x7FF
EXTENDED_CAN_MAX_ID = 0x1FFFFFFF
CAN_FD_DLC_TO_LENGTH = {
    0: 0,
    1: 1,
    2: 2,
    3: 3,
    4: 4,
    5: 5,
    6: 6,
    7: 7,
    8: 8,
    9: 12,
    10: 16,
    11: 20,
    12: 24,
    13: 32,
    14: 48,
    15: 64,
}
CAN_FD_LENGTH_TO_DLC = {length: dlc for dlc, length in CAN_FD_DLC_TO_LENGTH.items()}
_FRAME_HEADER = struct.Struct(">IBBH")


class CanValidationError(ValueError):
    """Raised for invalid raw CAN/CAN-FD frames."""


class ManualClock:
    def __init__(self, start_s: float = 0.0) -> None:
        self._now = float(start_s)

    def now(self) -> float:
        return self._now

    def advance(self, seconds: float) -> None:
        self._now += max(float(seconds), 0.0)


def dlc_to_payload_length(dlc: int, *, fd_format: bool) -> int:
    dlc = int(dlc)
    if fd_format:
        if dlc not in CAN_FD_DLC_TO_LENGTH:
            raise CanValidationError("CAN FD DLC must be 0..15")
        return CAN_FD_DLC_TO_LENGTH[dlc]
    if not 0 <= dlc <= 8:
        raise CanValidationError("Classic CAN DLC must be 0..8")
    return dlc


def payload_length_to_dlc(length: int, *, fd_format: bool) -> int:
    length = int(length)
    if fd_format:
        if length not in CAN_FD_LENGTH_TO_DLC:
            raise CanValidationError("CAN FD payload length must match a valid DLC capacity")
        return CAN_FD_LENGTH_TO_DLC[length]
    if not 0 <= length <= 8:
        raise CanValidationError("Classic CAN payload length must be 0..8")
    return length


@dataclass
class CanFrame:
    can_id: int = 0
    data: bytes = b""
    extended: bool = False
    fd_format: bool = False
    brs: bool = False
    esi: bool = False
    dlc: Optional[int] = None
    timestamp: float = 0.0
    channel: str = ""
    direction: str = ""

    def __init__(
        self,
        can_id: Optional[int] = None,
        data: bytes = b"",
        extended: bool = False,
        fd_format: bool = False,
        brs: bool = False,
        esi: bool = False,
        dlc: Optional[int] = None,
        timestamp: float = 0.0,
        channel: str = "",
        direction: str = "",
        *,
        arbitration_id: Optional[int] = None,
        is_extended_id: Optional[bool] = None,
        timestamp_ms: Optional[int] = None,
    ) -> None:
        if can_id is None:
            can_id = 0 if arbitration_id is None else arbitration_id
        if is_extended_id is not None:
            extended = bool(is_extended_id)
        if timestamp_ms is not None and not timestamp:
            timestamp = float(timestamp_ms) / 1000.0
        self.can_id = int(can_id)
        self.data = bytes(data)
        self.extended = bool(extended)
        self.fd_format = bool(fd_format)
        self.brs = bool(brs)
        self.esi = bool(esi)
        self.dlc = payload_length_to_dlc(len(self.data), fd_format=self.fd_format) if dlc is None else int(dlc)
        self.timestamp = float(timestamp)
        self.channel = str(channel)
        self.direction = str(direction)
        self.validate()

    @property
    def arbitration_id(self) -> int:
        return self.can_id

    @property
    def is_extended_id(self) -> bool:
        return self.extended

    @property
    def timestamp_ms(self) -> int:
        return int(self.timestamp * 1000)

    def validate(
        self,
        *,
        allow_classic_can: bool = True,
        allow_can_fd: bool = True,
    ) -> None:
        max_id = EXTENDED_CAN_MAX_ID if self.extended else CLASSIC_CAN_MAX_ID
        if not 0 <= int(self.can_id) <= max_id:
            raise CanValidationError("invalid CAN ID")
        if self.fd_format and not allow_can_fd:
            raise CanValidationError("CAN FD disabled")
        if not self.fd_format and not allow_classic_can:
            raise CanValidationError("Classic CAN disabled")
        expected_length = dlc_to_payload_length(int(self.dlc), fd_format=self.fd_format)
        if len(self.data) != expected_length:
            raise CanValidationError("payload length does not match DLC")
        if not self.fd_format and (self.brs or self.esi):
            raise CanValidationError("BRS/ESI are CAN FD fields")

    def to_dict(self) -> dict:
        return {
            "can_id": int(self.can_id),
            "arbitration_id": int(self.can_id),
            "extended": bool(self.extended),
            "is_extended_id": bool(self.extended),
            "fd_format": bool(self.fd_format),
            "brs": bool(self.brs),
            "esi": bool(self.esi),
            "dlc": int(self.dlc),
            "data_hex": self.data.hex(),
            "payload_length": len(self.data),
            "timestamp": float(self.timestamp),
            "timestamp_ms": self.timestamp_ms,
            "channel": self.channel,
            "direction": self.direction,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CanFrame":
        raw_id = data.get("can_id", data.get("arbitration_id", 0))
        if isinstance(raw_id, str):
            can_id = int(raw_id, 0)
        else:
            can_id = int(raw_id)
        payload = data.get("data", data.get("data_hex", ""))
        if isinstance(payload, bytes):
            frame_data = payload
        elif isinstance(payload, list):
            frame_data = bytes(int(item) & 0xFF for item in payload)
        else:
            text = str(payload).replace(" ", "")
            frame_data = bytes.fromhex(text) if text else b""
        return cls(
            can_id=can_id,
            data=frame_data,
            extended=bool(data.get("extended", data.get("is_extended_id", False))),
            fd_format=bool(data.get("fd_format", False)),
            brs=bool(data.get("brs", False)),
            esi=bool(data.get("esi", False)),
            dlc=int(data["dlc"]) if data.get("dlc") is not None else None,
            timestamp=float(data.get("timestamp", 0.0)),
            channel=str(data.get("channel", "")),
            direction=str(data.get("direction", "")),
            timestamp_ms=int(data["timestamp_ms"]) if data.get("timestamp_ms") is not None else None,
        )


def encode_can_frame(frame: CanFrame) -> bytes:
    frame.validate()
    flags = 0
    if frame.extended:
        flags |= 0x01
    if frame.fd_format:
        flags |= 0x02
    if frame.brs:
        flags |= 0x04
    if frame.esi:
        flags |= 0x08
    return _FRAME_HEADER.pack(int(frame.can_id), flags, int(frame.dlc), len(frame.data)) + frame.data


def decode_can_frame(payload: bytes, offset: int = 0) -> tuple[CanFrame, int]:
    if len(payload) - offset < _FRAME_HEADER.size:
        raise CanValidationError("CAN frame header truncated")
    can_id, flags, dlc, data_len = _FRAME_HEADER.unpack(payload[offset : offset + _FRAME_HEADER.size])
    offset += _FRAME_HEADER.size
    if len(payload) - offset < data_len:
        raise CanValidationError("CAN frame payload truncated")
    data = payload[offset : offset + data_len]
    offset += data_len
    frame = CanFrame(
        can_id=can_id,
        data=data,
        extended=bool(flags & 0x01),
        fd_format=bool(flags & 0x02),
        brs=bool(flags & 0x04),
        esi=bool(flags & 0x08),
        dlc=dlc,
    )
    return frame, offset


def encode_can_batch(frames: Iterable[CanFrame]) -> bytes:
    body = bytearray()
    count = 0
    for frame in frames:
        body.extend(encode_can_frame(frame))
        count += 1
    if count > 0xFFFF:
        raise CanValidationError("CAN batch too large")
    return struct.pack(">H", count) + bytes(body)


def decode_can_batch(payload: bytes) -> List[CanFrame]:
    if len(payload) < 2:
        raise CanValidationError("CAN batch header truncated")
    count = struct.unpack(">H", payload[:2])[0]
    frames: List[CanFrame] = []
    offset = 2
    for _ in range(count):
        frame, offset = decode_can_frame(payload, offset)
        frames.append(frame)
    if offset != len(payload):
        raise CanValidationError("CAN batch has trailing bytes")
    return frames


@dataclass
class CanBusStatus:
    enabled: bool = True
    mode: str = "virtual"
    channel: str = "vcan0"
    routing_network: str = "can0"
    frame_format: str = "can_fd"
    allow_classic_can: bool = True
    allow_can_fd: bool = True
    rx_queue_depth: int = 0
    tx_queue_depth: int = 0
    rx_queue_size: int = 256
    tx_queue_size: int = 256
    rx_frames: int = 0
    tx_frames: int = 0
    rx_overflows: int = 0
    tx_overflows: int = 0
    errors: int = 0
    last_activity: str = ""
    last_error: str = ""
    overflow_policy_rx: str = "drop_oldest"
    overflow_policy_tx: str = "drop_newest"
    loopback_enabled: bool = False
    config_id: str = ""
    active_routing_config_hash: str = ""
    active_routing_rx_count: int = 0
    active_routing_tx_count: int = 0

    def to_dict(self) -> dict:
        return {
            "enabled": self.enabled,
            "mode": self.mode,
            "channel": self.channel,
            "routing_network": self.routing_network,
            "frame_format": self.frame_format,
            "allow_classic_can": self.allow_classic_can,
            "allow_can_fd": self.allow_can_fd,
            "rx_queue_depth": self.rx_queue_depth,
            "tx_queue_depth": self.tx_queue_depth,
            "rx_queue_size": self.rx_queue_size,
            "tx_queue_size": self.tx_queue_size,
            "rx_frames": self.rx_frames,
            "tx_frames": self.tx_frames,
            "rx_overflows": self.rx_overflows,
            "tx_overflows": self.tx_overflows,
            "errors": self.errors,
            "last_activity": self.last_activity,
            "last_error": self.last_error,
            "overflow_policy_rx": self.overflow_policy_rx,
            "overflow_policy_tx": self.overflow_policy_tx,
            "loopback_enabled": self.loopback_enabled,
            "config_id": self.config_id,
            "active_routing_config_hash": self.active_routing_config_hash,
            "active_routing_rx_count": self.active_routing_rx_count,
            "active_routing_tx_count": self.active_routing_tx_count,
        }


@dataclass
class GpioState:
    irq_to_rpi: bool = False
    rpi_ready_to_stm: bool = False
    boot_or_service_req: bool = False
    reset_asserted: bool = False

    def to_dict(self) -> dict:
        return {
            "irq_to_rpi": self.irq_to_rpi,
            "rpi_ready_to_stm": self.rpi_ready_to_stm,
            "boot_or_service_req": self.boot_or_service_req,
            "reset_asserted": self.reset_asserted,
        }


@dataclass
class AdcSample:
    channel: str
    value: float

    def to_dict(self) -> dict:
        return {"channel": self.channel, "value": float(self.value)}


@dataclass
class QueueStatus:
    can_rx_pending: int = 0
    can_tx_pending: int = 0
    dropped_rx_frames: int = 0
    dropped_tx_frames: int = 0

    def to_dict(self) -> dict:
        return {
            "can_rx_pending": int(self.can_rx_pending),
            "can_tx_pending": int(self.can_tx_pending),
            "dropped_rx_frames": int(self.dropped_rx_frames),
            "dropped_tx_frames": int(self.dropped_tx_frames),
        }


@dataclass
class ErrorStatus:
    flags: Dict[str, bool] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return dict(self.flags)
