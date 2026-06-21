from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_ROOT = REPO_ROOT / "sysadmin" / "scripts"
if str(SCRIPTS_ROOT) not in sys.path:
    sys.path.append(str(SCRIPTS_ROOT))

import simple_toml  # type: ignore


@dataclass
class Channel:
    channel_id: str
    source: str
    category: str
    display_name: str
    parameter: str = ""
    unit: str = ""
    network: str = ""
    dbc_id: str = ""
    message: str = ""
    signal: str = ""
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    choices: dict[str, str] = field(default_factory=dict)
    readable: bool = True
    writable: bool = False
    rx_observable: bool = False
    tx_capable: bool = False
    tx_enabled: bool = False
    producer_source: str = ""
    quality_supported: bool = False
    default_widget_type: str = "numeric"
    allowed_widget_types: list[str] = field(default_factory=lambda: ["numeric", "gauge", "graph", "table"])
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel_id": self.channel_id,
            "source": self.source,
            "category": self.category,
            "network": self.network,
            "dbc_id": self.dbc_id,
            "message": self.message,
            "signal": self.signal,
            "parameter": self.parameter,
            "display_name": self.display_name,
            "unit": self.unit,
            "min": self.minimum,
            "max": self.maximum,
            "choices": dict(self.choices),
            "readable": self.readable,
            "writable": self.writable,
            "rx_observable": self.rx_observable,
            "tx_capable": self.tx_capable,
            "tx_enabled": self.tx_enabled,
            "producer_source": self.producer_source,
            "quality_supported": self.quality_supported,
            "default_widget_type": self.default_widget_type,
            "allowed_widget_types": list(self.allowed_widget_types),
            "warnings": list(self.warnings),
        }


@dataclass
class ChannelCatalog:
    project_root: Path
    channels: list[Channel]
    warnings: list[str] = field(default_factory=list)

    def by_id(self) -> dict[str, Channel]:
        return {channel.channel_id: channel for channel in self.channels}

    def filter(
        self,
        *,
        source: Optional[str] = None,
        category: Optional[str] = None,
        rx: bool = False,
        tx: bool = False,
        writable: bool = False,
        readable: bool = False,
        search: Optional[str] = None,
        network: Optional[str] = None,
        dbc_id: Optional[str] = None,
    ) -> list[Channel]:
        result = list(self.channels)
        if source:
            result = [item for item in result if item.source.lower() == source.lower()]
        if category:
            needle = category.lower()
            result = [item for item in result if needle in item.category.lower()]
        if rx:
            result = [item for item in result if item.rx_observable]
        if tx:
            result = [item for item in result if item.tx_capable]
        if writable:
            result = [item for item in result if item.writable]
        if readable:
            result = [item for item in result if item.readable]
        if network:
            result = [item for item in result if item.network.lower() == network.lower()]
        if dbc_id:
            result = [item for item in result if item.dbc_id.lower() == dbc_id.lower()]
        if search:
            needle = search.lower()
            result = [
                item
                for item in result
                if needle in " ".join(
                    [
                        item.channel_id,
                        item.display_name,
                        item.parameter,
                        item.message,
                        item.signal,
                        item.category,
                    ]
                ).lower()
            ]
        return result


def load_channel_catalog(project_root: Path) -> ChannelCatalog:
    project_root = project_root.resolve()
    artefact_dir = project_root / "artefacts"
    warnings: list[str] = []
    channels: list[Channel] = []
    can_catalog = _load_toml(artefact_dir / "can_signal_catalog.toml")
    can_config = _load_toml(artefact_dir / "can_config.toml")
    registry = _load_toml(artefact_dir / "dbc_registry.toml")
    stm_io = _load_toml(artefact_dir / "stm_io_config.toml")

    warnings.extend(_legacy_warnings(artefact_dir, can_catalog, registry))
    channels.extend(_can_channels(can_catalog, can_config))
    channels.extend(_stm_telemetry_channels(stm_io))
    channels.extend(_parameter_channels(project_root, channels, can_config))
    warnings.extend(_deduplicate_channels(channels))
    channels.sort(key=lambda item: (item.category.lower(), item.display_name.lower(), item.channel_id.lower()))
    return ChannelCatalog(project_root=project_root, channels=channels, warnings=warnings)


def _can_channels(catalog: Mapping[str, Any], config: Mapping[str, Any]) -> list[Channel]:
    tx_enabled = _tx_enabled_set(config)
    channels: list[Channel] = []
    for message in catalog.get("messages", []) or []:
        if not isinstance(message, Mapping):
            continue
        network = str(message.get("network", "can0"))
        dbc_id = str(message.get("dbc_id") or message.get("dbc") or "dbc")
        message_name = str(message.get("name", ""))
        rx_observable = bool(message.get("rx_observable", False))
        tx_capable = bool(message.get("tx_capable", False))
        for signal in message.get("signals", []) or []:
            if not isinstance(signal, Mapping):
                continue
            signal_name = str(signal.get("name", ""))
            parameter = str(signal.get("parameter", signal_name))
            enabled = (network, message_name, signal_name) in tx_enabled
            writable = bool(tx_capable and enabled)
            allowed = ["numeric", "gauge", "graph", "table"]
            if writable:
                allowed.append("control")
            channel_id = _channel_id(network, dbc_id, message_name, signal_name)
            channels.append(
                Channel(
                    channel_id=channel_id,
                    source="stm32_can",
                    category="CAN / TX" if tx_capable and not rx_observable else "CAN / RX",
                    network=network,
                    dbc_id=dbc_id,
                    message=message_name,
                    signal=signal_name,
                    parameter=parameter,
                    display_name=f"{message_name}.{signal_name}",
                    unit=str(signal.get("unit", "")),
                    minimum=_optional_float(signal.get("min")),
                    maximum=_optional_float(signal.get("max")),
                    choices=_string_dict(signal.get("choices") or {}),
                    readable=rx_observable,
                    writable=writable,
                    rx_observable=rx_observable,
                    tx_capable=tx_capable,
                    tx_enabled=enabled,
                    producer_source="stm32_can",
                    quality_supported=rx_observable,
                    default_widget_type="control" if writable and not rx_observable else "numeric",
                    allowed_widget_types=allowed,
                    warnings=[] if not tx_capable or enabled else ["TX capable but not enabled in can_config.toml"],
                )
            )
    return channels


def _stm_telemetry_channels(stm_io: Mapping[str, Any]) -> list[Channel]:
    stm = stm_io.get("stm") if isinstance(stm_io.get("stm"), Mapping) else {}
    telemetry = stm.get("telemetry") if isinstance(stm.get("telemetry"), Mapping) else {}
    channels: list[Channel] = []
    for entry in telemetry.get("channels", []) or []:
        if not isinstance(entry, Mapping):
            continue
        parameter = str(entry.get("parameter", "")).strip()
        if not parameter:
            continue
        channels.append(
            Channel(
                channel_id=f"stm32_telemetry.{_safe_id(parameter)}",
                source="stm32_telemetry",
                category="STM Telemetry",
                parameter=parameter,
                signal=str(entry.get("channel", "")),
                display_name=parameter,
                readable=True,
                writable=False,
                producer_source="stm32_telemetry",
                quality_supported=True,
                default_widget_type="numeric",
            )
        )
    return channels


def _parameter_channels(project_root: Path, existing: Iterable[Channel], can_config: Mapping[str, Any]) -> list[Channel]:
    seen_parameters = {channel.parameter for channel in existing if channel.parameter}
    simulation_enabled = bool((((can_config.get("can") or {}).get("simulation") or {}).get("enabled", False)))
    channels: list[Channel] = []
    for param in _load_parameters(project_root):
        name = str(param.get("name", "")).strip()
        if not name or name in seen_parameters:
            continue
        producer = str(param.get("producer_source", "")).lower()
        if "synthetic" in producer and not simulation_enabled:
            continue
        source, category, prefix = _parameter_source_category(producer, str(param.get("category", "")))
        writable = bool(param.get("writable", False))
        allowed = ["numeric", "gauge", "graph", "table"]
        if writable:
            allowed.append("control")
        channels.append(
            Channel(
                channel_id=f"{prefix}.{_safe_id(name)}",
                source=source,
                category=category,
                parameter=name,
                display_name=name,
                unit=str(param.get("unit", "")),
                readable=True,
                writable=writable,
                producer_source=str(param.get("producer_source", "")),
                quality_supported=source in {"stm32_can", "stm32_telemetry"},
                default_widget_type="control" if writable else "numeric",
                allowed_widget_types=allowed,
            )
        )
    return channels


def _load_parameters(project_root: Path) -> list[dict[str, Any]]:
    candidates = [
        project_root / "build" / "parameters.toml",
        project_root / "artefacts" / "active" / "parameters.toml",
        REPO_ROOT / "sysadmin" / "build" / "parameters.toml",
        REPO_ROOT / "sysadmin" / "params" / "pi_params.toml",
        REPO_ROOT / "sysadmin" / "params" / "stm_params.toml",
    ]
    params: list[dict[str, Any]] = []
    seen: set[str] = set()
    for path in candidates:
        data = _load_toml(path)
        for item in data.get("parameters", []) or []:
            if not isinstance(item, Mapping):
                continue
            name = str(item.get("name", "")).strip()
            if not name or name in seen:
                continue
            seen.add(name)
            params.append(dict(item))
    return params


def _legacy_warnings(artefact_dir: Path, can_catalog: Mapping[str, Any], registry: Mapping[str, Any]) -> list[str]:
    warnings: list[str] = []
    messages = can_catalog.get("messages") or []
    registry_entries = registry.get("dbc_files") if isinstance(registry.get("dbc_files"), list) else []
    registry_path = artefact_dir / "dbc_registry.toml"
    if messages and not registry_path.exists():
        warnings.append("Legacy CAN artefacts detected: dbc_registry.toml is missing. Re-import the source DBC before rebuild.")
    schema = can_catalog.get("schema") if isinstance(can_catalog.get("schema"), Mapping) else {}
    source_file = str(schema.get("source_file", ""))
    if source_file.startswith("dbc/") and not (artefact_dir / source_file).exists():
        warnings.append(f"DBC source file referenced by catalog is missing: {source_file}")
    if registry_entries:
        for entry in registry_entries:
            if isinstance(entry, Mapping) and not (artefact_dir / str(entry.get("path", ""))).exists():
                warnings.append(f"DBC registry entry points to a missing file: {entry.get('id')}")
    return warnings


def _deduplicate_channels(channels: list[Channel]) -> list[str]:
    warnings: list[str] = []
    seen: dict[str, Channel] = {}
    for channel in channels:
        existing = seen.get(channel.channel_id)
        if existing:
            channel.warnings.append(f"Duplicate channel_id also used by {existing.display_name}")
            warnings.append(f"Duplicate channel_id: {channel.channel_id}")
        else:
            seen[channel.channel_id] = channel
    return warnings


def _tx_enabled_set(config: Mapping[str, Any]) -> set[tuple[str, str, str]]:
    can = config.get("can") if isinstance(config.get("can"), Mapping) else {}
    result: set[tuple[str, str, str]] = set()
    for item in can.get("tx_enable", []) or []:
        if isinstance(item, Mapping) and bool(item.get("enabled", False)):
            result.add(
                (
                    str(item.get("network", "can0")),
                    str(item.get("message", "")),
                    str(item.get("signal", "")),
                )
            )
    return result


def _parameter_source_category(producer: str, fallback_category: str) -> tuple[str, str, str]:
    if producer == "runtime_control":
        return "runtime_control", "Runtime", "runtime"
    if producer in {"host_windows", "raspi_system"} or producer.startswith("host_"):
        return "raspi_system", "Raspberry System", "raspi"
    if producer == "stm32_can":
        return "stm32_can", "STM CAN", "stm32_can"
    if producer.startswith("stm32"):
        return "stm32_telemetry", "STM Telemetry", "stm32_telemetry"
    if "synthetic" in producer:
        return "synthetic", "Simulation", "sim"
    category = fallback_category or "Runtime"
    return producer or "runtime_control", category, _safe_id(producer or category)


def _channel_id(network: str, dbc_id: str, message: str, signal: str) -> str:
    return ".".join(_safe_id(part) for part in (network, dbc_id, message, signal) if part)


def _safe_id(value: Any) -> str:
    text = str(value).strip()
    result = []
    for char in text:
        result.append(char if char.isalnum() or char in {"_", "-"} else "_")
    return "".join(result).strip("_") or "channel"


def _optional_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _string_dict(value: Mapping[Any, Any]) -> dict[str, str]:
    return {str(key): str(item) for key, item in value.items()} if isinstance(value, Mapping) else {}


def _load_toml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = simple_toml.load(path)
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}

