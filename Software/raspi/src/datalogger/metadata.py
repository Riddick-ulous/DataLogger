from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, List, Optional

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
    unit: Optional[str]
    source_device: Optional[str] = None
    address: Optional[str] = None
    path: Optional[str] = None
    category: Optional[str] = None
    description: Optional[str] = None

    def to_dict(self) -> dict:
        data = asdict(self)
        # remove None fields for compactness
        return {key: value for key, value in data.items() if value is not None or key in {"unit", "description"}}

    @classmethod
    def from_dict(cls, data: dict) -> "VariableDescriptor":
        return cls(
            identifier=data["identifier"],
            numeric_id=int(data["numeric_id"]),
            type_hint=data["type_hint"],
            storage_bytes=int(data["storage_bytes"]),
            rate_hz=int(data.get("rate_hz", 0)),
            gain=float(data.get("gain", 1.0)),
            offset=float(data.get("offset", 0.0)),
            writable=bool(data.get("writable", False)),
            unit=data.get("unit"),
            source_device=data.get("source_device"),
            address=data.get("address"),
            path=data.get("path"),
            category=data.get("category"),
            description=data.get("description"),
        )


class MetadataTable:
    def __init__(
        self,
        variables: Iterable[VariableDescriptor],
        version: str,
        *,
        device_id: Optional[str] = None,
        device_role: Optional[str] = None,
        generated_at: Optional[str] = None,
    ) -> None:
        self.variables: List[VariableDescriptor] = list(variables)
        self.version = version
        self.device_id = device_id
        self.device_role = device_role
        self.generated_at = generated_at or datetime.now(timezone.utc).isoformat()

    @classmethod
    def from_log_configuration(
        cls,
        config: LogConfiguration,
        *,
        writable_ids: Iterable[int] | None = None,
        device_id: Optional[str] = None,
        device_role: Optional[str] = None,
        version: str = "0.1.0",
    ) -> "MetadataTable":
        writable = set(writable_ids or [])
        descriptors: List[VariableDescriptor] = []
        for channel in config.iter_channels():
            descriptors.append(
                VariableDescriptor(
                    identifier=f"{channel.device or 'stm'}.ch{channel.channel_id}",
                    numeric_id=channel.channel_id,
                    type_hint=channel.type_hint,
                    storage_bytes=channel.dlc_bytes,
                    rate_hz=channel.rate_hz,
                    gain=channel.gain,
                    offset=channel.offset,
                    writable=channel.channel_id in writable,
                    unit=None,
                    source_device=channel.device,
                    address=channel.address,
                    path=channel.path,
                )
            )
        return cls(descriptors, version, device_id=device_id, device_role=device_role)

    @classmethod
    def from_json_dict(cls, data: dict) -> "MetadataTable":
        device_info = data.get("device", {})
        variables = [VariableDescriptor.from_dict(item) for item in data.get("variables", [])]
        return cls(
            variables,
            version=data.get("version", "0.0"),
            device_id=device_info.get("id"),
            device_role=device_info.get("role"),
            generated_at=data.get("generated_at"),
        )

    @classmethod
    def from_json_file(cls, path: Path) -> "MetadataTable":
        import json

        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            text = path.read_text(encoding="utf-8-sig")
        else:
            if text.startswith("\ufeff"):
                text = text.lstrip("\ufeff")
        data = json.loads(text)
        return cls.from_json_dict(data)

    def to_json_dict(self) -> dict:
        payload = {
            "version": self.version,
            "generated_at": self.generated_at,
            "variables": [var.to_dict() for var in self.variables],
            "crc32": self.crc32(),
        }
        if self.device_id or self.device_role:
            device = {}
            if self.device_id:
                device["id"] = self.device_id
            if self.device_role:
                device["role"] = self.device_role
            payload["device"] = device
        return payload

    def to_json_file(self, path: Path) -> None:
        import json

        path.write_text(json.dumps(self.to_json_dict(), indent=2), encoding="utf-8")

    def crc32(self) -> int:
        crc = 0xFFFFFFFF
        crc = _crc32_update(crc, self.version.encode("utf-8"))
        if self.device_id:
            crc = _crc32_update(crc, self.device_id.encode("utf-8"))
        if self.device_role:
            crc = _crc32_update(crc, self.device_role.encode("utf-8"))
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
            if var.source_device:
                crc = _crc32_update(crc, var.source_device.encode("utf-8"))
            if var.address:
                crc = _crc32_update(crc, var.address.encode("utf-8"))
            if var.path:
                crc = _crc32_update(crc, var.path.encode("utf-8"))
            if var.category:
                crc = _crc32_update(crc, var.category.encode("utf-8"))
            if var.description:
                crc = _crc32_update(crc, var.description.encode("utf-8"))
        return crc ^ 0xFFFFFFFF


def _crc32_update(crc: int, data: bytes) -> int:
    for byte in data:
        crc ^= byte
        for _ in range(8):
            mask = -(crc & 1)
            crc = (crc >> 1) ^ (0xEDB88320 & mask)
    return crc

