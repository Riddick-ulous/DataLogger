from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class CanFrame:
    arbitration_id: int
    data: bytes
    is_extended_id: bool = False
    timestamp_ms: int = 0

    def to_dict(self) -> dict:
        return {
            "arbitration_id": int(self.arbitration_id),
            "data_hex": self.data.hex(),
            "is_extended_id": bool(self.is_extended_id),
            "timestamp_ms": int(self.timestamp_ms),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CanFrame":
        return cls(
            arbitration_id=int(data.get("arbitration_id", 0)),
            data=bytes.fromhex(str(data.get("data_hex", ""))),
            is_extended_id=bool(data.get("is_extended_id", False)),
            timestamp_ms=int(data.get("timestamp_ms", 0)),
        )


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
