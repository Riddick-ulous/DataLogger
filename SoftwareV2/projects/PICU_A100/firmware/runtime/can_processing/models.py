from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class CanSignalDefinition:
    network: str
    message: str
    signal: str
    parameter: str
    start_bit: int
    bit_length: int
    byte_order: str
    signed: bool
    factor: float
    offset: float
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    unit: str = ""
    timeout_ms: Optional[int] = None
    choices: dict[int, str] = field(default_factory=dict)
    default_value: Optional[float] = None


@dataclass(frozen=True)
class CanMessageDefinition:
    network: str
    name: str
    can_id: int
    extended: bool
    fd_format: bool
    dlc: int
    rx_observable: bool
    tx_capable: bool
    signals: list[CanSignalDefinition]
    transmitter: str = ""
    receivers: list[str] = field(default_factory=list)


@dataclass
class DecodedCanSignal:
    parameter: str
    value: Optional[float]
    unit: str
    valid: bool
    source: str
    timestamp: float
    raw_can_id: int
    raw_message_name: str
    raw_signal_name: str
    quality: str = "valid"
    age_ms: Optional[int] = None
    decode_error: Optional[str] = None
    timeout_ms: Optional[int] = None
    default_value: Optional[float] = None


@dataclass
class CanParameterValue:
    parameter: str
    value: Optional[float]
    unit: str
    source: str
    valid: bool
    quality: str
    last_update: float
    age_ms: int
    raw_can_id: Optional[int]
    raw_message_name: str
    raw_signal_name: str
    timeout_ms: Optional[int] = None
    decode_error: Optional[str] = None
    default_value: Optional[float] = None

    def to_dict(self) -> dict:
        return {
            "parameter": self.parameter,
            "value": self.value,
            "unit": self.unit,
            "source": self.source,
            "valid": self.valid,
            "quality": self.quality,
            "last_update": self.last_update,
            "age_ms": self.age_ms,
            "raw_can_id": self.raw_can_id,
            "raw_message_name": self.raw_message_name,
            "raw_signal_name": self.raw_signal_name,
            "timeout_ms": self.timeout_ms,
            "decode_error": self.decode_error,
            "default_value": self.default_value,
        }
