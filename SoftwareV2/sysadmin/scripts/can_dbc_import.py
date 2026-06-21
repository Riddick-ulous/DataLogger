from __future__ import annotations

import hashlib
import importlib
import json
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

SCRIPT_ROOT = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_ROOT.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import simple_toml  # type: ignore


class DbcImportError(RuntimeError):
    pass


@dataclass
class SignalSpec:
    name: str
    start_bit: int
    bit_length: int
    byte_order: str
    signed: bool
    factor: float
    offset: float
    unit: str = ""
    minimum: Optional[float] = None
    maximum: Optional[float] = None
    receivers: list[str] = field(default_factory=list)
    choices: dict[int, str] = field(default_factory=dict)
    default_value: Optional[float] = None
    timeout_ms: Optional[int] = None


@dataclass
class MessageSpec:
    name: str
    can_id: int
    extended: bool
    fd_format: bool
    dlc: int
    transmitter: str
    receivers: list[str]
    signals: list[SignalSpec]
    cycle_time_ms: Optional[int] = None
    network: str = "can0"
    dbc_name: str = "default"
    rx_observable: bool = False
    tx_capable: bool = False
    ignored: bool = False


@dataclass
class DbcModel:
    source_path: Path
    nodes: list[str]
    messages: list[MessageSpec]
    warnings: list[str] = field(default_factory=list)


def default_can_signal_catalog() -> dict[str, Any]:
    return {
        "schema": {
            "version": 1,
            "source": "none",
            "source_file": "",
            "local_node": "",
        },
        "networks": [],
        "messages": [],
    }


def default_can_config() -> dict[str, Any]:
    return {
        "can": {
            "schema_version": 1,
            "enabled": False,
            "default_network": "can0",
            "local_node": {"name": "", "observe_all": False},
            "runtime": {
                "missing_value_policy": "mark_invalid",
                "invalid_value_policy": "mark_invalid",
                "default_rx_timeout_ms": 500,
                "log_unknown_frames": True,
                "accept_unknown_frames": False,
            },
            "resources": {
                "max_rx_filters": 64,
                "max_tx_allowlist_entries": 64,
                "max_routed_ids": 128,
                "max_live_signals": 256,
            },
            "role_overrides": {
                "force_rx_messages": [],
                "force_tx_messages": [],
                "ignore_messages": [],
            },
            "signal_overrides": [],
            "live_signals": [],
            "logging_signals": [],
            "tx_enable": [],
            "tx_defaults": [],
            "simulation": {
                "enabled": False,
                "profile": "dbc_rx_sim",
                "default_period_ms": 100,
                "random_seed": 1234,
                "messages": [],
            },
        }
    }


def default_can_routing_config() -> dict[str, Any]:
    return {
        "schema": {"version": 1, "config_hash": ""},
        "rx_routes": [],
        "tx_allow": [],
    }


def load_existing_can_artifact_bundle(artefact_dir: Path) -> dict[str, Any]:
    return {
        "signal_catalog": _load_toml_or_default(artefact_dir / "can_signal_catalog.toml", default_can_signal_catalog),
        "can_config": _load_toml_or_default(artefact_dir / "can_config.toml", default_can_config),
        "routing_config": _load_toml_or_default(artefact_dir / "can_routing_config.toml", default_can_routing_config),
    }


def import_dbc_into_project(project_root: Path, dbc_path: Path, local_node: Optional[str]) -> dict[str, Any]:
    project_root = project_root.resolve()
    dbc_path = dbc_path.resolve()
    if not dbc_path.exists():
        raise DbcImportError(f"DBC file not found: {dbc_path}")
    artefact_dir = project_root / "artefacts"
    artefact_dir.mkdir(parents=True, exist_ok=True)
    dbc_dir = artefact_dir / "dbc"
    dbc_dir.mkdir(parents=True, exist_ok=True)

    model = parse_dbc_file(dbc_path)
    if not local_node:
        available = ", ".join(model.nodes) if model.nodes else "<none>"
        raise DbcImportError(f"--local-node is required. Available nodes: {available}")
    if local_node not in model.nodes:
        available = ", ".join(model.nodes) if model.nodes else "<none>"
        raise DbcImportError(f"local_node '{local_node}' not found in DBC. Available nodes: {available}")

    target_dbc = dbc_dir / dbc_path.name
    shutil.copy2(dbc_path, target_dbc)

    existing_bundle = load_existing_can_artifact_bundle(artefact_dir)
    can_config = build_can_config(existing_bundle.get("can_config"), local_node=local_node)
    apply_role_derivation(model, can_config)
    signal_catalog = build_signal_catalog(model, source_file=f"dbc/{target_dbc.name}", local_node=local_node)
    routing_config = build_routing_config(signal_catalog, can_config)

    catalog_text = dump_can_signal_catalog(signal_catalog)
    config_text = dump_can_config(can_config)
    routing_config["schema"]["config_hash"] = stable_hash(
        {
            "rx_routes": routing_config.get("rx_routes", []),
            "tx_allow": routing_config.get("tx_allow", []),
        }
    )
    routing_text = dump_can_routing_config(routing_config)

    validate_generated_toml(catalog_text)
    validate_generated_toml(config_text)
    validate_generated_toml(routing_text)

    write_atomic_text(artefact_dir / "can_signal_catalog.toml", catalog_text)
    write_atomic_text(artefact_dir / "can_config.toml", config_text)
    write_atomic_text(artefact_dir / "can_routing_config.toml", routing_text)

    ignored_messages = [msg for msg in model.messages if msg.ignored]
    rx_messages = [msg for msg in model.messages if msg.rx_observable]
    tx_messages = [msg for msg in model.messages if msg.tx_capable]
    fd_messages = [msg for msg in model.messages if msg.fd_format]
    total_signals = sum(len(msg.signals) for msg in model.messages)
    return {
        "dbc_file": str(target_dbc),
        "local_node": local_node,
        "messages_total": len(model.messages),
        "signals_total": total_signals,
        "rx_messages": len(rx_messages),
        "tx_messages": len(tx_messages),
        "can_fd_messages": len(fd_messages),
        "ignored_messages": len(ignored_messages),
        "warnings": list(model.warnings),
        "artefacts": {
            "can_signal_catalog": str(artefact_dir / "can_signal_catalog.toml"),
            "can_config": str(artefact_dir / "can_config.toml"),
            "can_routing_config": str(artefact_dir / "can_routing_config.toml"),
            "dbc_copy": str(target_dbc),
        },
    }


def parse_dbc_file(path: Path) -> DbcModel:
    try:
        cantools = importlib.import_module("cantools")
    except Exception:
        return _parse_dbc_minimal(path)
    try:
        db = cantools.database.load_file(str(path))
    except Exception as exc:
        raise DbcImportError(f"failed to parse DBC '{path}': {exc}") from None
    nodes = sorted({str(node.name) for node in getattr(db, "nodes", []) if getattr(node, "name", None)})
    messages: list[MessageSpec] = []
    warnings: list[str] = []
    dbc_name = path.stem
    for message in db.messages:
        if any(getattr(signal, "is_multiplexer", lambda: False)() if callable(getattr(signal, "is_multiplexer", None)) else getattr(signal, "is_multiplexer", False) for signal in message.signals):
            warnings.append(f"message '{message.name}' uses multiplexing and may be only partially supported")
        receivers = sorted(
            {
                str(receiver)
                for signal in message.signals
                for receiver in getattr(signal, "receivers", []) or []
            }
        )
        if not receivers:
            receivers = sorted(str(receiver) for receiver in getattr(message, "receivers", []) or [])
        transmitter = ""
        senders = getattr(message, "senders", []) or []
        if senders:
            transmitter = str(senders[0])
        signals: list[SignalSpec] = []
        for signal in message.signals:
            if getattr(signal, "multiplexer_ids", None):
                warnings.append(f"signal '{message.name}.{signal.name}' has multiplex ids and may need manual review")
            choices = {}
            raw_choices = getattr(signal, "choices", None) or {}
            for key, value in raw_choices.items():
                try:
                    choices[int(key)] = str(value)
                except (TypeError, ValueError):
                    continue
            signals.append(
                SignalSpec(
                    name=str(signal.name),
                    start_bit=int(signal.start),
                    bit_length=int(signal.length),
                    byte_order="little_endian" if str(signal.byte_order).lower().startswith("little") else "big_endian",
                    signed=bool(signal.is_signed),
                    factor=float(signal.scale),
                    offset=float(signal.offset),
                    unit=str(signal.unit or ""),
                    minimum=float(signal.minimum) if signal.minimum is not None else None,
                    maximum=float(signal.maximum) if signal.maximum is not None else None,
                    receivers=sorted(str(item) for item in (getattr(signal, "receivers", []) or [])),
                    choices=choices,
                )
            )
        messages.append(
            MessageSpec(
                name=str(message.name),
                can_id=int(message.frame_id),
                extended=bool(message.is_extended_frame),
                fd_format=bool(getattr(message, "is_fd", False)),
                dlc=int(message.length),
                transmitter=transmitter,
                receivers=receivers,
                signals=signals,
                cycle_time_ms=int(message.cycle_time) if getattr(message, "cycle_time", None) is not None else None,
                network="can0",
                dbc_name=dbc_name,
            )
        )
    return DbcModel(source_path=path, nodes=nodes, messages=messages, warnings=warnings)


def _parse_dbc_minimal(path: Path) -> DbcModel:
    text = path.read_text(encoding="utf-8")
    nodes: list[str] = []
    messages: list[MessageSpec] = []
    warnings: list[str] = []
    dbc_name = path.stem
    current: Optional[MessageSpec] = None
    val_map: dict[tuple[int, str], dict[int, str]] = {}
    fd_ids: set[int] = set()

    bo_re = re.compile(r"^BO_\s+(\d+)\s+(\w+)\s*:\s*(\d+)\s+(\w+)")
    sg_re = re.compile(
        r'^SG_\s+(\w+)(?:\s+\w+)?\s*:\s*(\d+)\|(\d+)@([01])([+-])\s+\(([^\s,]+),([^)]+)\)\s+\[([^\|]*)\|([^\]]*)\]\s+"([^"]*)"\s*(.*)$'
    )
    val_re = re.compile(r'^VAL_\s+(\d+)\s+(\w+)\s+(.*);$')
    vframe_re = re.compile(r'^BA_\s+"VFrameFormat"\s+BO_\s+(\d+)\s+(\d+)\s*;')
    cycle_re = re.compile(r'^BA_\s+"GenMsgCycleTime"\s+BO_\s+(\d+)\s+(\d+)\s*;')

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("BU_:"):
            nodes = [item for item in line[4:].strip().split() if item]
            continue
        match = bo_re.match(line)
        if match:
            can_id = int(match.group(1))
            current = MessageSpec(
                name=match.group(2),
                can_id=can_id,
                extended=can_id > 0x7FF,
                fd_format=False,
                dlc=int(match.group(3)),
                transmitter=match.group(4),
                receivers=[],
                signals=[],
                dbc_name=dbc_name,
            )
            messages.append(current)
            continue
        match = sg_re.match(line)
        if match and current is not None:
            receivers = [item.strip() for item in match.group(11).split(",") if item.strip() and item.strip() != "Vector__XXX"]
            signal = SignalSpec(
                name=match.group(1),
                start_bit=int(match.group(2)),
                bit_length=int(match.group(3)),
                byte_order="little_endian" if match.group(4) == "1" else "big_endian",
                signed=(match.group(5) == "-"),
                factor=float(match.group(6)),
                offset=float(match.group(7)),
                unit=match.group(10),
                minimum=_parse_optional_float(match.group(8)),
                maximum=_parse_optional_float(match.group(9)),
                receivers=receivers,
            )
            current.signals.append(signal)
            current.receivers = sorted({*current.receivers, *receivers})
            continue
        match = val_re.match(line)
        if match:
            can_id = int(match.group(1))
            signal_name = match.group(2)
            payload = match.group(3)
            choices: dict[int, str] = {}
            for choice_match in re.finditer(r'(-?\d+)\s+"([^"]*)"', payload):
                choices[int(choice_match.group(1))] = choice_match.group(2)
            val_map[(can_id, signal_name)] = choices
            continue
        match = vframe_re.match(line)
        if match:
            can_id = int(match.group(1))
            raw_value = int(match.group(2))
            if raw_value >= 14:
                fd_ids.add(can_id)
            continue
        match = cycle_re.match(line)
        if match:
            can_id = int(match.group(1))
            cycle_ms = int(match.group(2))
            for msg in messages:
                if msg.can_id == can_id:
                    msg.cycle_time_ms = cycle_ms
                    break

    if not messages:
        raise DbcImportError(f"failed to parse DBC '{path}': no messages found")
    for msg in messages:
        msg.fd_format = msg.can_id in fd_ids or msg.dlc > 8
        for signal in msg.signals:
            signal.choices = val_map.get((msg.can_id, signal.name), {})
    return DbcModel(source_path=path, nodes=nodes, messages=messages, warnings=warnings)


def build_can_config(existing: Optional[Mapping[str, Any]], *, local_node: str) -> dict[str, Any]:
    base = default_can_config()
    current = _clone(existing) if isinstance(existing, Mapping) else {}
    if "can" in current and isinstance(current.get("can"), Mapping):
        current_can = dict(current["can"])
        merged = dict(base["can"])
        for key, value in current_can.items():
            merged[key] = _clone(value)
    else:
        merged = dict(base["can"])
    merged["enabled"] = True
    local_node_block = dict(merged.get("local_node") or {})
    local_node_block["name"] = local_node
    local_node_block.setdefault("observe_all", False)
    merged["local_node"] = local_node_block
    merged.setdefault("runtime", _clone(base["can"]["runtime"]))
    merged.setdefault("resources", _clone(base["can"]["resources"]))
    merged.setdefault("role_overrides", _clone(base["can"]["role_overrides"]))
    merged.setdefault("signal_overrides", [])
    merged.setdefault("live_signals", [])
    merged.setdefault("logging_signals", [])
    merged.setdefault("tx_enable", [])
    merged.setdefault("tx_defaults", [])
    merged.setdefault("simulation", _clone(base["can"]["simulation"]))
    return {"can": merged}


def apply_role_derivation(model: DbcModel, can_config: Mapping[str, Any]) -> None:
    can = can_config.get("can") or {}
    local_node = str((can.get("local_node") or {}).get("name") or "")
    observe_all = bool((can.get("local_node") or {}).get("observe_all", False))
    role_overrides = can.get("role_overrides") or {}
    force_rx = set(_normalize_match_keys(role_overrides.get("force_rx_messages") or []))
    force_tx = set(_normalize_match_keys(role_overrides.get("force_tx_messages") or []))
    ignore = set(_normalize_match_keys(role_overrides.get("ignore_messages") or []))
    signal_overrides = can.get("signal_overrides") or []

    for msg in model.messages:
        base_tx = bool(local_node and msg.transmitter == local_node)
        has_receivers = bool(msg.receivers)
        receiver_match = local_node in msg.receivers if local_node else False
        base_rx = bool(msg.transmitter != local_node and (observe_all or not has_receivers or receiver_match))
        keyset = set(_message_match_keys(msg))
        msg.ignored = bool(keyset & ignore)
        msg.rx_observable = base_rx or bool(keyset & force_rx)
        msg.tx_capable = base_tx or bool(keyset & force_tx)
        if msg.ignored:
            msg.rx_observable = False
            msg.tx_capable = False
        for override in signal_overrides:
            if not isinstance(override, Mapping):
                continue
            if str(override.get("message", "")) != msg.name:
                continue
            direction = str(override.get("direction", "")).lower()
            if direction == "ignore":
                msg.rx_observable = False
                msg.tx_capable = False
            elif direction == "rx":
                msg.rx_observable = True
            elif direction == "tx":
                msg.tx_capable = True
            elif direction == "both":
                msg.rx_observable = True
                msg.tx_capable = True


def build_signal_catalog(model: DbcModel, *, source_file: str, local_node: str) -> dict[str, Any]:
    catalog = default_can_signal_catalog()
    catalog["schema"] = {
        "version": 1,
        "source": "dbc",
        "source_file": source_file,
        "local_node": local_node,
        "imported_at": datetime.now(timezone.utc).isoformat(),
    }
    catalog["networks"] = [
        {
            "name": "can0",
            "dbc": model.source_path.stem,
            "frame_format_default": "can_fd" if any(msg.fd_format for msg in model.messages) else "classic",
        }
    ]
    messages: list[dict[str, Any]] = []
    for msg in model.messages:
        signals = []
        for signal in msg.signals:
            entry: dict[str, Any] = {
                "name": signal.name,
                "parameter": signal.name,
                "start_bit": signal.start_bit,
                "bit_length": signal.bit_length,
                "byte_order": signal.byte_order,
                "signed": signal.signed,
                "factor": signal.factor,
                "offset": signal.offset,
                "unit": signal.unit,
            }
            if signal.minimum is not None:
                entry["min"] = signal.minimum
            if signal.maximum is not None:
                entry["max"] = signal.maximum
            if signal.choices:
                entry["choices"] = dict(signal.choices)
            if signal.default_value is not None:
                entry["default_value"] = signal.default_value
            if signal.timeout_ms is not None:
                entry["timeout_ms"] = signal.timeout_ms
            signals.append(entry)
        messages.append(
            {
                "network": msg.network,
                "dbc": msg.dbc_name,
                "name": msg.name,
                "can_id": _hex_id(msg.can_id),
                "extended": msg.extended,
                "fd_format": msg.fd_format,
                "dlc": msg.dlc,
                "transmitter": msg.transmitter,
                "receivers": list(msg.receivers),
                "rx_observable": msg.rx_observable,
                "tx_capable": msg.tx_capable,
                "cycle_time_ms": msg.cycle_time_ms,
                "signals": signals,
            }
        )
    catalog["messages"] = messages
    return catalog


def build_routing_config(signal_catalog: Mapping[str, Any], can_config: Mapping[str, Any]) -> dict[str, Any]:
    resources = ((can_config.get("can") or {}).get("resources") or {})
    tx_enable_entries = (can_config.get("can") or {}).get("tx_enable") or []
    tx_enabled_messages = {
        (str(entry.get("network", "can0")), str(entry.get("message", "")))
        for entry in tx_enable_entries
        if isinstance(entry, Mapping) and bool(entry.get("enabled", False))
    }

    rx_routes: list[dict[str, Any]] = []
    tx_allow: list[dict[str, Any]] = []
    for message in signal_catalog.get("messages", []) or []:
        if not isinstance(message, Mapping):
            continue
        network = str(message.get("network", "can0"))
        route = {
            "network": network,
            "can_id": str(message.get("can_id")),
            "extended": bool(message.get("extended", False)),
            "fd_format": bool(message.get("fd_format", False)),
            "enabled": True,
        }
        if bool(message.get("rx_observable", False)):
            rx_routes.append({**route, "queue": "rx0"})
        if bool(message.get("tx_capable", False)) and (network, str(message.get("name", ""))) in tx_enabled_messages:
            tx_allow.append(route)

    _check_resource_limit("max_rx_filters", len(rx_routes), resources)
    _check_resource_limit("max_tx_allowlist_entries", len(tx_allow), resources)
    _check_resource_limit("max_routed_ids", len(rx_routes) + len(tx_allow), resources)

    routing = default_can_routing_config()
    routing["rx_routes"] = rx_routes
    routing["tx_allow"] = tx_allow
    return routing


def dump_can_signal_catalog(catalog: Mapping[str, Any]) -> str:
    lines = []
    schema = catalog.get("schema") or {}
    lines.append("[schema]\n")
    for key in ("version", "source", "source_file", "local_node", "imported_at"):
        if key in schema:
            lines.append(f"{key} = {_toml_value(schema[key])}\n")
    lines.append("\n")
    for network in catalog.get("networks", []) or []:
        lines.append("[[networks]]\n")
        for key in ("name", "dbc", "frame_format_default"):
            lines.append(f"{key} = {_toml_value(network.get(key))}\n")
        lines.append("\n")
    for message in catalog.get("messages", []) or []:
        lines.append("[[messages]]\n")
        for key in ("network", "dbc", "name", "can_id", "extended", "fd_format", "dlc", "transmitter", "receivers", "rx_observable", "tx_capable", "cycle_time_ms"):
            value = message.get(key)
            if value is None:
                continue
            lines.append(f"{key} = {_toml_value(value)}\n")
        lines.append("\n")
        for signal in message.get("signals", []) or []:
            lines.append("[[messages.signals]]\n")
            for key in ("name", "parameter", "start_bit", "bit_length", "byte_order", "signed", "factor", "offset", "unit", "min", "max", "choices", "default_value", "timeout_ms"):
                value = signal.get(key)
                if value is None:
                    continue
                lines.append(f"{key} = {_toml_value(value)}\n")
            lines.append("\n")
    return "".join(lines)


def dump_can_config(config: Mapping[str, Any]) -> str:
    can = config.get("can") or {}
    lines = ["[can]\n"]
    for key in ("schema_version", "enabled", "default_network"):
        lines.append(f"{key} = {_toml_value(can.get(key))}\n")
    lines.append("\n[can.local_node]\n")
    local_node = can.get("local_node") or {}
    for key in ("name", "observe_all"):
        lines.append(f"{key} = {_toml_value(local_node.get(key))}\n")
    lines.append("\n[can.runtime]\n")
    runtime = can.get("runtime") or {}
    for key in ("missing_value_policy", "invalid_value_policy", "default_rx_timeout_ms", "log_unknown_frames", "accept_unknown_frames"):
        lines.append(f"{key} = {_toml_value(runtime.get(key))}\n")
    lines.append("\n[can.resources]\n")
    resources = can.get("resources") or {}
    for key in ("max_rx_filters", "max_tx_allowlist_entries", "max_routed_ids", "max_live_signals"):
        lines.append(f"{key} = {_toml_value(resources.get(key))}\n")
    lines.append("\n[can.role_overrides]\n")
    role_overrides = can.get("role_overrides") or {}
    for key in ("force_rx_messages", "force_tx_messages", "ignore_messages"):
        lines.append(f"{key} = {_toml_value(role_overrides.get(key, []))}\n")
    lines.append("\n")
    lines.append("\n[can.simulation]\n")
    simulation = can.get("simulation") or {}
    for key in ("enabled", "profile", "default_period_ms", "random_seed"):
        if key in simulation:
            lines.append(f"{key} = {_toml_value(simulation.get(key))}\n")
    lines.append("\n")
    for entry in simulation.get("messages", []) or []:
        if not isinstance(entry, Mapping):
            continue
        lines.append("[[can.simulation.messages]]\n")
        for item_key, item_value in entry.items():
            if item_key == "signals":
                continue
            lines.append(f"{item_key} = {_toml_value(item_value)}\n")
        lines.append("\n")
        for signal_entry in entry.get("signals", []) or []:
            if not isinstance(signal_entry, Mapping):
                continue
            lines.append("[[can.simulation.messages.signals]]\n")
            for item_key, item_value in signal_entry.items():
                lines.append(f"{item_key} = {_toml_value(item_value)}\n")
            lines.append("\n")
    for key in ("signal_overrides", "live_signals", "logging_signals", "tx_enable", "tx_defaults"):
        for entry in can.get(key, []) or []:
            if not isinstance(entry, Mapping):
                continue
            lines.append(f"[[can.{key}]]\n")
            for item_key, item_value in entry.items():
                lines.append(f"{item_key} = {_toml_value(item_value)}\n")
            lines.append("\n")
    return "".join(lines)


def dump_can_routing_config(config: Mapping[str, Any]) -> str:
    schema = config.get("schema") or {}
    lines = ["[schema]\n"]
    for key in ("version", "config_hash"):
        lines.append(f"{key} = {_toml_value(schema.get(key))}\n")
    lines.append("\n")
    for key in ("rx_routes", "tx_allow"):
        for entry in config.get(key, []) or []:
            lines.append(f"[[{key}]]\n")
            for item_key, item_value in entry.items():
                lines.append(f"{item_key} = {_toml_value(item_value)}\n")
            lines.append("\n")
    return "".join(lines)


def validate_generated_toml(text: str) -> None:
    simple_toml.loads(text)


def write_atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp_path.write_text(text, encoding="utf-8")
    os.replace(tmp_path, path)


def stable_hash(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12]


def _check_resource_limit(key: str, count: int, resources: Mapping[str, Any]) -> None:
    limit = int(resources.get(key, 0) or 0)
    if limit > 0 and count > limit:
        raise DbcImportError(f"resource limit exceeded: {key}={limit}, needed={count}")


def _message_match_keys(message: MessageSpec) -> list[str]:
    return [
        message.name.lower(),
        _hex_id(message.can_id).lower(),
        f"{message.network}:{message.name}".lower(),
        f"{message.network}:{_hex_id(message.can_id)}".lower(),
    ]


def _normalize_match_keys(values: Iterable[Any]) -> list[str]:
    return [str(value).strip().lower() for value in values if str(value).strip()]


def _hex_id(can_id: int) -> str:
    return f"0x{can_id:X}"


def _parse_optional_float(raw: str) -> Optional[float]:
    raw = raw.strip()
    if not raw:
        return None
    try:
        return float(raw)
    except ValueError:
        return None


def _clone(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _clone(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clone(item) for item in value]
    return value


def _load_toml_or_default(path: Path, default_factory):
    if not path.exists():
        return default_factory()
    return _clone(simple_toml.load(path))


def _toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "\"\""
    if isinstance(value, str):
        escaped = value.replace("\\", "\\\\").replace("\"", "\\\"")
        return f"\"{escaped}\""
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        items = ", ".join(f"{key} = {_toml_value(item)}" for key, item in value.items())
        return "{ " + items + " }"
    raise TypeError(f"unsupported TOML value: {value!r}")
