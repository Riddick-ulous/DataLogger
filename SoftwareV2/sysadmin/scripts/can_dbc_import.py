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


DBC_REGISTRY_NAME = "dbc_registry.toml"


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


def default_dbc_registry() -> dict[str, Any]:
    return {
        "schema": {"version": 1},
        "dbc_files": [],
    }


def load_existing_can_artifact_bundle(artefact_dir: Path) -> dict[str, Any]:
    return {
        "signal_catalog": _load_toml_or_default(artefact_dir / "can_signal_catalog.toml", default_can_signal_catalog),
        "can_config": _load_toml_or_default(artefact_dir / "can_config.toml", default_can_config),
        "routing_config": _load_toml_or_default(artefact_dir / "can_routing_config.toml", default_can_routing_config),
    }


def load_dbc_registry(project_root: Path) -> dict[str, Any]:
    artefact_dir = project_root / "artefacts"
    registry = _load_toml_or_default(artefact_dir / DBC_REGISTRY_NAME, default_dbc_registry)
    registry.setdefault("schema", {"version": 1})
    registry.setdefault("dbc_files", [])
    if not isinstance(registry.get("dbc_files"), list):
        registry["dbc_files"] = []
    return registry


def import_dbc_into_project(
    project_root: Path,
    dbc_path: Path,
    local_node: Optional[str],
    *,
    dbc_id: Optional[str] = None,
) -> dict[str, Any]:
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
    registry = load_dbc_registry(project_root)
    previous_registry = _clone(registry)
    target_existed = target_dbc.exists()
    previous_target_bytes = target_dbc.read_bytes() if target_existed else None
    shutil.copy2(dbc_path, target_dbc)
    source_hash = sha256_file(target_dbc)
    entry = _upsert_registry_entry(
        registry,
        dbc_id=dbc_id or _make_registry_id(dbc_path.stem),
        filename=target_dbc.name,
        path=f"dbc/{target_dbc.name}",
        file_hash=source_hash,
        local_node=local_node,
        source_original=str(dbc_path),
        model=model,
    )
    try:
        write_dbc_registry(project_root, registry)
        rebuild = rebuild_can_artifacts_from_registry(project_root)
    except Exception:
        write_dbc_registry(project_root, previous_registry)
        if target_existed and previous_target_bytes is not None:
            target_dbc.write_bytes(previous_target_bytes)
        elif target_dbc.exists():
            target_dbc.unlink()
        raise

    return {
        "dbc_file": str(target_dbc),
        "dbc_id": entry["id"],
        "local_node": local_node,
        "messages_total": entry["messages_total"],
        "signals_total": entry["signals_total"],
        "rx_messages": entry["rx_messages"],
        "tx_messages": entry["tx_messages"],
        "can_fd_messages": entry["can_fd_messages"],
        "ignored_messages": rebuild.get("ignored_messages", 0),
        "warnings": list(model.warnings) + list(rebuild.get("warnings", [])),
        "registry": str(artefact_dir / DBC_REGISTRY_NAME),
        "artefacts": rebuild["artefacts"] | {"dbc_copy": str(target_dbc)},
    }


def rebuild_can_artifacts_from_registry(project_root: Path) -> dict[str, Any]:
    project_root = project_root.resolve()
    artefact_dir = project_root / "artefacts"
    artefact_dir.mkdir(parents=True, exist_ok=True)
    registry_path = artefact_dir / DBC_REGISTRY_NAME
    registry = load_dbc_registry(project_root)
    enabled_entries = [entry for entry in registry.get("dbc_files", []) if isinstance(entry, Mapping) and bool(entry.get("enabled", True))]
    existing_bundle = load_existing_can_artifact_bundle(artefact_dir)
    if not registry_path.exists() and (existing_bundle.get("signal_catalog") or {}).get("messages"):
        raise DbcImportError(
            f"{DBC_REGISTRY_NAME} is missing but existing CAN artefacts contain messages. "
            "Import the source DBC first so the registry can own future rebuilds."
        )
    primary_local_node = _primary_local_node(enabled_entries, existing_bundle.get("can_config"))
    can_config = build_can_config(existing_bundle.get("can_config"), local_node=primary_local_node)

    model_entries: list[tuple[DbcModel, Mapping[str, Any]]] = []
    warnings: list[str] = []
    for entry in enabled_entries:
        dbc_rel = Path(str(entry.get("path", "")))
        dbc_path = artefact_dir / dbc_rel
        if not dbc_path.exists():
            raise DbcImportError(f"enabled DBC entry '{entry.get('id')}' points to missing file: {dbc_rel}")
        model = parse_dbc_file(dbc_path)
        local_node = str(entry.get("local_node", "") or primary_local_node)
        if local_node not in model.nodes:
            available = ", ".join(model.nodes) if model.nodes else "<none>"
            raise DbcImportError(f"local_node '{local_node}' for DBC '{entry.get('id')}' not found. Available nodes: {available}")
        role_config = _clone(can_config)
        role_config.setdefault("can", {}).setdefault("local_node", {})["name"] = local_node
        apply_role_derivation(model, role_config)
        model_entries.append((model, entry))
        warnings.extend(model.warnings)

    if not model_entries:
        can_config["can"]["enabled"] = False
    signal_catalog = build_merged_signal_catalog(model_entries, primary_local_node=primary_local_node, registry=registry)
    warnings.extend(signal_catalog.pop("_warnings", []) or [])
    routing_config = build_routing_config(signal_catalog, can_config)
    routing_config["schema"]["config_hash"] = stable_hash(
        {
            "rx_routes": routing_config.get("rx_routes", []),
            "tx_allow": routing_config.get("tx_allow", []),
        }
    )
    warnings.extend(_find_stale_can_config_references(signal_catalog, can_config))

    catalog_text = dump_can_signal_catalog(signal_catalog)
    config_text = dump_can_config(can_config)
    registry_text = dump_dbc_registry(registry)
    routing_text = dump_can_routing_config(routing_config)
    validate_generated_toml(catalog_text)
    validate_generated_toml(config_text)
    validate_generated_toml(registry_text)
    validate_generated_toml(routing_text)
    write_atomic_text(artefact_dir / "can_signal_catalog.toml", catalog_text)
    write_atomic_text(artefact_dir / "can_config.toml", config_text)
    write_atomic_text(artefact_dir / DBC_REGISTRY_NAME, registry_text)
    write_atomic_text(artefact_dir / "can_routing_config.toml", routing_text)

    rx_messages = [msg for model, _entry in model_entries for msg in model.messages if msg.rx_observable]
    tx_messages = [msg for model, _entry in model_entries for msg in model.messages if msg.tx_capable]
    ignored_messages = [msg for model, _entry in model_entries for msg in model.messages if msg.ignored]
    fd_messages = [msg for model, _entry in model_entries for msg in model.messages if msg.fd_format]
    total_signals = sum(len(msg.signals) for model, _entry in model_entries for msg in model.messages)
    return {
        "enabled_dbc_files": len(enabled_entries),
        "messages_total": sum(len(model.messages) for model, _entry in model_entries),
        "signals_total": total_signals,
        "rx_messages": len(rx_messages),
        "tx_messages": len(tx_messages),
        "can_fd_messages": len(fd_messages),
        "ignored_messages": len(ignored_messages),
        "warnings": warnings,
        "artefacts": {
            "dbc_registry": str(artefact_dir / DBC_REGISTRY_NAME),
            "can_signal_catalog": str(artefact_dir / "can_signal_catalog.toml"),
            "can_config": str(artefact_dir / "can_config.toml"),
            "can_routing_config": str(artefact_dir / "can_routing_config.toml"),
        },
    }


def set_dbc_enabled(project_root: Path, dbc_id: str, enabled: bool) -> dict[str, Any]:
    registry = load_dbc_registry(project_root.resolve())
    previous_registry = _clone(registry)
    entry = _find_registry_entry(registry, dbc_id)
    entry["enabled"] = bool(enabled)
    try:
        write_dbc_registry(project_root, registry)
        result = rebuild_can_artifacts_from_registry(project_root)
    except Exception:
        write_dbc_registry(project_root, previous_registry)
        raise
    result["dbc_id"] = dbc_id
    result["enabled"] = bool(enabled)
    return result


def remove_dbc_from_project(project_root: Path, dbc_id: str, *, delete_file: bool = False) -> dict[str, Any]:
    project_root = project_root.resolve()
    registry = load_dbc_registry(project_root)
    previous_registry = _clone(registry)
    entry = _find_registry_entry(registry, dbc_id)
    registry["dbc_files"] = [item for item in registry.get("dbc_files", []) if not (isinstance(item, Mapping) and str(item.get("id")) == dbc_id)]
    removed_path = project_root / "artefacts" / str(entry.get("path", ""))
    removed_bytes = removed_path.read_bytes() if delete_file and removed_path.exists() else None
    if delete_file and removed_path.exists():
        removed_path.unlink()
    try:
        write_dbc_registry(project_root, registry)
        result = rebuild_can_artifacts_from_registry(project_root)
    except Exception:
        write_dbc_registry(project_root, previous_registry)
        if delete_file and removed_bytes is not None and not removed_path.exists():
            removed_path.parent.mkdir(parents=True, exist_ok=True)
            removed_path.write_bytes(removed_bytes)
        raise
    result["dbc_id"] = dbc_id
    result["removed"] = True
    result["deleted_file"] = bool(delete_file)
    return result


def write_dbc_registry(project_root: Path, registry: Mapping[str, Any]) -> None:
    artefact_dir = project_root.resolve() / "artefacts"
    write_atomic_text(artefact_dir / DBC_REGISTRY_NAME, dump_dbc_registry(registry))


def list_dbc_files(project_root: Path) -> dict[str, Any]:
    project_root = project_root.resolve()
    artefact_dir = project_root / "artefacts"
    registry_path = artefact_dir / DBC_REGISTRY_NAME
    registry = load_dbc_registry(project_root)
    existing_bundle = load_existing_can_artifact_bundle(artefact_dir)
    existing_messages = (existing_bundle.get("signal_catalog") or {}).get("messages") or []
    return {
        "registry": str(registry_path),
        "registry_exists": registry_path.exists(),
        "legacy_can_artifacts": (not registry_path.exists()) and bool(existing_messages),
        "legacy_message_count": len(existing_messages),
        "dbc_files": list(registry.get("dbc_files", []) or []),
    }


def build_merged_signal_catalog(
    model_entries: list[tuple[DbcModel, Mapping[str, Any]]],
    *,
    primary_local_node: str,
    registry: Mapping[str, Any],
) -> dict[str, Any]:
    catalog = default_can_signal_catalog()
    catalog["schema"] = {
        "version": 1,
        "source": "dbc_registry",
        "source_file": DBC_REGISTRY_NAME,
        "local_node": primary_local_node,
        "imported_at": datetime.now(timezone.utc).isoformat(),
        "regenerated_at": datetime.now(timezone.utc).isoformat(),
        "registry_hash": stable_hash(registry.get("dbc_files", [])),
    }
    networks: dict[tuple[str, str], dict[str, Any]] = {}
    messages: list[dict[str, Any]] = []
    seen_names: dict[tuple[str, str, str], str] = {}
    seen_frames: dict[tuple[str, int, bool, bool], str] = {}
    for model, entry in model_entries:
        dbc_id = str(entry.get("id", model.source_path.stem))
        partial = build_signal_catalog(
            model,
            source_file=str(entry.get("path", f"dbc/{model.source_path.name}")),
            local_node=str(entry.get("local_node", primary_local_node)),
        )
        for network in partial.get("networks", []) or []:
            if not isinstance(network, Mapping):
                continue
            key = (str(network.get("name", "can0")), str(network.get("dbc", model.source_path.stem)))
            networks.setdefault(key, dict(network) | {"dbc_id": dbc_id})
        for message in partial.get("messages", []) or []:
            if not isinstance(message, Mapping):
                continue
            network = str(message.get("network", "can0"))
            name = str(message.get("name", ""))
            can_id = _parse_can_id(message.get("can_id", 0))
            frame_key = (network, can_id, bool(message.get("extended", False)), bool(message.get("fd_format", False)))
            name_key = (network, dbc_id, name)
            source_label = f"{dbc_id}:{name}"
            if name_key in seen_names:
                raise DbcImportError(f"duplicate CAN message name in catalog: {network}/{name} from {seen_names[name_key]} and {source_label}")
            if frame_key in seen_frames:
                raise DbcImportError(f"duplicate CAN frame id in catalog: {network}/{_hex_id(can_id)} from {seen_frames[frame_key]} and {source_label}")
            seen_names[name_key] = source_label
            seen_frames[frame_key] = source_label
            enriched = dict(message)
            enriched["dbc_id"] = dbc_id
            enriched["source_file"] = str(entry.get("path", ""))
            messages.append(enriched)
    catalog_warnings = _scope_duplicate_signal_parameters(messages)
    catalog["networks"] = list(networks.values())
    catalog["messages"] = messages
    if catalog_warnings:
        catalog["_warnings"] = catalog_warnings
    return catalog


def _scope_duplicate_signal_parameters(messages: list[dict[str, Any]]) -> list[str]:
    occurrences: dict[tuple[str, str], list[tuple[dict[str, Any], dict[str, Any]]]] = {}
    message_name_counts: dict[tuple[str, str, str], int] = {}
    for message in messages:
        network = str(message.get("network", "can0"))
        dbc_id = str(message.get("dbc_id") or message.get("dbc") or "dbc")
        name = str(message.get("name", ""))
        message_name_counts[(network, dbc_id, name)] = message_name_counts.get((network, dbc_id, name), 0) + 1
        for signal in message.get("signals", []) or []:
            if not isinstance(signal, dict):
                continue
            parameter = str(signal.get("parameter", signal.get("name", "")))
            occurrences.setdefault((network, parameter), []).append((message, signal))
    warnings: list[str] = []
    for (_network, alias), items in sorted(occurrences.items(), key=lambda item: item[0]):
        if len(items) <= 1:
            continue
        for message, signal in items:
            dbc_id = str(message.get("dbc_id") or message.get("dbc") or "dbc")
            message_name = str(message.get("name", "message"))
            signal_name = str(signal.get("name", alias))
            duplicate_message = message_name_counts.get((str(message.get("network", "can0")), dbc_id, message_name), 0) > 1
            scoped = _scoped_parameter_name(
                dbc_id,
                message_name,
                signal_name,
                can_id=str(message.get("can_id", "")) if duplicate_message else "",
            )
            if signal.get("parameter") != scoped:
                signal["parameter"] = scoped
                warnings.append(
                    f"parameter alias {alias} duplicated; using scoped parameter {scoped}"
                )
    return warnings


def _scoped_parameter_name(dbc_id: str, message: str, signal: str, *, can_id: str = "") -> str:
    parts = [dbc_id]
    if can_id:
        parts.append(can_id)
    parts.extend([message, signal])
    return ".".join(_safe_identifier(part) for part in parts if str(part).strip())


def _safe_identifier(value: Any) -> str:
    text = str(value).strip()
    result = []
    for char in text:
        result.append(char if char.isalnum() or char in {"_", "-"} else "_")
    return "".join(result).strip("_") or "item"


def _upsert_registry_entry(
    registry: dict[str, Any],
    *,
    dbc_id: str,
    filename: str,
    path: str,
    file_hash: str,
    local_node: str,
    source_original: str,
    model: DbcModel,
) -> dict[str, Any]:
    now = datetime.now(timezone.utc).isoformat()
    signals_total = sum(len(msg.signals) for msg in model.messages)
    rx_messages = [msg for msg in model.messages if msg.transmitter != local_node and (not msg.receivers or local_node in msg.receivers)]
    tx_messages = [msg for msg in model.messages if msg.transmitter == local_node]
    fd_messages = [msg for msg in model.messages if msg.fd_format]
    entry = {
        "id": dbc_id,
        "filename": filename,
        "path": path,
        "hash": file_hash,
        "enabled": True,
        "local_node": local_node,
        "imported_at": now,
        "source_original": source_original,
        "messages_total": len(model.messages),
        "signals_total": signals_total,
        "rx_messages": len(rx_messages),
        "tx_messages": len(tx_messages),
        "can_fd_messages": len(fd_messages),
        "warnings": list(model.warnings),
    }
    entries = registry.setdefault("dbc_files", [])
    for index, existing in enumerate(entries):
        if not isinstance(existing, Mapping):
            continue
        if str(existing.get("id")) == dbc_id or str(existing.get("path")) == path:
            prior_import = existing.get("imported_at")
            merged = dict(existing)
            merged.update(entry)
            if prior_import:
                merged["first_imported_at"] = existing.get("first_imported_at", prior_import)
            entries[index] = merged
            return merged
    entries.append(entry)
    return entry


def _find_registry_entry(registry: Mapping[str, Any], dbc_id: str) -> dict[str, Any]:
    for entry in registry.get("dbc_files", []) or []:
        if isinstance(entry, dict) and str(entry.get("id")) == str(dbc_id):
            return entry
    raise DbcImportError(f"DBC registry entry not found: {dbc_id}")


def _primary_local_node(entries: list[Mapping[str, Any]], existing_config: Any) -> str:
    for entry in entries:
        node = str(entry.get("local_node", "") or "").strip()
        if node:
            return node
    if isinstance(existing_config, Mapping):
        node = (((existing_config.get("can") or {}).get("local_node") or {}).get("name") or "")
        if str(node).strip():
            return str(node)
    return ""


def _find_stale_can_config_references(signal_catalog: Mapping[str, Any], can_config: Mapping[str, Any]) -> list[str]:
    signals = {
        (
            str(message.get("network", "can0")),
            str(message.get("name", "")),
            str(signal.get("name", "")),
        )
        for message in signal_catalog.get("messages", []) or []
        if isinstance(message, Mapping)
        for signal in message.get("signals", []) or []
        if isinstance(signal, Mapping)
    }
    warnings: list[str] = []
    can = can_config.get("can") or {}
    for section in ("live_signals", "logging_signals", "tx_enable", "tx_defaults"):
        for entry in can.get(section, []) or []:
            if not isinstance(entry, Mapping):
                continue
            key = (
                str(entry.get("network", "can0")),
                str(entry.get("message", "")),
                str(entry.get("signal", "")),
            )
            if key not in signals:
                warnings.append(f"stale {section} reference: {key[0]}/{key[1]}/{key[2]}")
    return warnings


def _make_registry_id(seed: str) -> str:
    text = re.sub(r"[^a-zA-Z0-9]+", "_", str(seed).strip()).strip("_").lower()
    return text or "dbc"


def _is_dbc_node_name(value: str) -> bool:
    text = str(value).strip()
    return bool(text and text != "Vector__XXX" and re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", text))


def _merge_node_names(declared: Iterable[str], inferred: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for node in declared:
        if _is_dbc_node_name(str(node)) and str(node) not in seen:
            result.append(str(node))
            seen.add(str(node))
    for node in sorted({str(item) for item in inferred if _is_dbc_node_name(str(item))}):
        if node not in seen:
            result.append(node)
            seen.add(node)
    return result


def _nodes_from_messages(messages: Iterable[MessageSpec]) -> set[str]:
    nodes: set[str] = set()
    for message in messages:
        if _is_dbc_node_name(message.transmitter):
            nodes.add(message.transmitter)
        for receiver in message.receivers:
            if _is_dbc_node_name(receiver):
                nodes.add(receiver)
        for signal in message.signals:
            for receiver in signal.receivers:
                if _is_dbc_node_name(receiver):
                    nodes.add(receiver)
    return nodes


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_dbc_nodes(dbc_path: Path) -> list[str]:
    """Return declared and inferred DBC node names without requiring cantools."""
    text = dbc_path.read_text(encoding="utf-8")
    declared: list[str] = []
    inferred: set[str] = set()
    bo_re = re.compile(r"^BO_\s+\d+\s+\w+\s*:\s*\d+\s+(\w+)")
    sg_re = re.compile(
        r'^SG_\s+\w+(?:\s+\w+)?\s*:\s*\d+\|\d+@[01][+-]\s+\([^\)]*\)\s+\[[^\]]*\]\s+"[^"]*"\s*(.*)$'
    )
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("BU_:"):
            for item in line[4:].strip().split():
                if _is_dbc_node_name(item) and item not in declared:
                    declared.append(item)
            continue
        match = bo_re.match(line)
        if match and _is_dbc_node_name(match.group(1)):
            inferred.add(match.group(1))
            continue
        match = sg_re.match(line)
        if match:
            for item in match.group(1).split(","):
                node = item.strip()
                if _is_dbc_node_name(node):
                    inferred.add(node)
    return _merge_node_names(declared, inferred)


def parse_dbc_file(path: Path) -> DbcModel:
    try:
        cantools = importlib.import_module("cantools")
    except Exception:
        return _parse_dbc_minimal(path)
    try:
        db = cantools.database.load_file(str(path))
    except Exception as exc:
        raise DbcImportError(f"failed to parse DBC '{path}': {exc}") from None
    declared_nodes = [str(node.name) for node in getattr(db, "nodes", []) if getattr(node, "name", None)]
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
    nodes = _merge_node_names(declared_nodes, _nodes_from_messages(messages))
    return DbcModel(source_path=path, nodes=nodes, messages=messages, warnings=warnings)


def _parse_dbc_minimal(path: Path) -> DbcModel:
    text = path.read_text(encoding="utf-8")
    declared_nodes: list[str] = []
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
            declared_nodes = [item for item in line[4:].strip().split() if _is_dbc_node_name(item)]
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
    nodes = _merge_node_names(declared_nodes, _nodes_from_messages(messages))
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
    for key in ("version", "source", "source_file", "local_node", "imported_at", "regenerated_at", "registry_hash"):
        if key in schema:
            lines.append(f"{key} = {_toml_value(schema[key])}\n")
    lines.append("\n")
    for network in catalog.get("networks", []) or []:
        lines.append("[[networks]]\n")
        for key in ("name", "dbc", "dbc_id", "frame_format_default"):
            if key in network:
                lines.append(f"{key} = {_toml_value(network.get(key))}\n")
        lines.append("\n")
    for message in catalog.get("messages", []) or []:
        lines.append("[[messages]]\n")
        for key in ("network", "dbc", "dbc_id", "source_file", "name", "can_id", "extended", "fd_format", "dlc", "transmitter", "receivers", "rx_observable", "tx_capable", "cycle_time_ms"):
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


def dump_dbc_registry(registry: Mapping[str, Any]) -> str:
    schema = registry.get("schema") or {}
    lines = ["[schema]\n"]
    lines.append(f"version = {_toml_value(schema.get('version', 1))}\n\n")
    for entry in registry.get("dbc_files", []) or []:
        if not isinstance(entry, Mapping):
            continue
        lines.append("[[dbc_files]]\n")
        for key in (
            "id",
            "filename",
            "path",
            "hash",
            "enabled",
            "local_node",
            "imported_at",
            "first_imported_at",
            "source_original",
            "messages_total",
            "signals_total",
            "rx_messages",
            "tx_messages",
            "can_fd_messages",
            "warnings",
        ):
            if key in entry:
                lines.append(f"{key} = {_toml_value(entry.get(key))}\n")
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


def _parse_can_id(value: Any) -> int:
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return 0
    return int(text, 16 if text.lower().startswith("0x") else 10)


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
