from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Iterable, List

from .config import ChannelDefinition, LogConfiguration


@dataclass(frozen=True)
class VariableDescriptor:
    identifier: str
    numeric_id: int
    type_hint: str
    storage_bytes: int
    rate_hz: int
    gain: float
    offset: float
    writable: bool
    unit: str | None

    def to_dict(self) -> dict:
        result = asdict(self)
        return result


class MetadataTable:
    def __init__(self, variables: Iterable[VariableDescriptor], version: str) -> None:
        self.variables: List[VariableDescriptor] = list(variables)
        self.version = version

    @classmethod
    def from_log_configuration(cls, config: LogConfiguration, *, writable_ids: Iterable[int] | None = None) -> "MetadataTable":
        writable = set(writable_ids or [])
        descriptors = []
        for channel in config.iter_channels():
            descriptors.append(
                VariableDescriptor(
                    identifier=f"stm.ch{channel.channel_id}",
                    numeric_id=channel.channel_id,
                    type_hint=channel.type_hint,
                    storage_bytes=channel.dlc_bytes,
                    rate_hz=channel.rate_hz,
                    gain=channel.gain,
                    offset=channel.offset,
                    writable=channel.channel_id in writable,
                    unit=None,
                )
            )
        return cls(descriptors, version="0.1.0")

    def to_json_dict(self) -> dict:
        return {
            "version": self.version,
            "variables": [var.to_dict() for var in self.variables],
            "crc32": self.crc32(),
        }

    def crc32(self) -> int:
        crc = 0xFFFFFFFF
        for var in self.variables:
            crc = _crc32_update(crc, var.identifier.encode("utf-8"))
            crc = _crc32_update(crc, var.numeric_id.to_bytes(2, "little"))
            crc = _crc32_update(crc, var.storage_bytes.to_bytes(1, "little"))
            crc = _crc32_update(crc, var.rate_hz.to_bytes(2, "little", signed=False))
            crc = _crc32_update(crc, float(var.gain).hex().encode("ascii"))
            crc = _crc32_update(crc, float(var.offset).hex().encode("ascii"))
            crc = _crc32_update(crc, b"1" if var.writable else b"0")
            if var.unit:
                crc = _crc32_update(crc, var.unit.encode("utf-8"))
        return crc ^ 0xFFFFFFFF


def _crc32_update(crc: int, data: bytes) -> int:
    for byte in data:
        crc ^= byte
        for _ in range(8):
            mask = -(crc & 1)
            crc = (crc >> 1) ^ (0xEDB88320 & mask)
    return crc
