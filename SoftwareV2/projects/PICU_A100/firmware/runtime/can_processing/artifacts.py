from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Any, Mapping

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = RUNTIME_ROOT.parents[3]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore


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
        "schema": {
            "version": 1,
            "config_hash": "",
        },
        "rx_routes": [],
        "tx_allow": [],
    }


def load_can_signal_catalog(artefact_dir: Path) -> dict[str, Any]:
    data = _load_artifact(
        artefact_dir / "can_signal_catalog.toml",
        default_factory=default_can_signal_catalog,
    )
    data.setdefault("networks", [])
    data.setdefault("messages", [])
    data.setdefault("schema", {})
    return data


def load_can_config(artefact_dir: Path) -> dict[str, Any]:
    data = _load_artifact(
        artefact_dir / "can_config.toml",
        default_factory=default_can_config,
    )
    data.setdefault("can", {})
    can = data["can"]
    if isinstance(can, dict):
        can.setdefault("local_node", {})
        can.setdefault("runtime", {})
        can.setdefault("resources", {})
        can.setdefault("role_overrides", {})
        can.setdefault("signal_overrides", [])
        can.setdefault("live_signals", [])
        can.setdefault("logging_signals", [])
        can.setdefault("tx_enable", [])
        can.setdefault("tx_defaults", [])
        can.setdefault("simulation", {})
        simulation = can["simulation"]
        if isinstance(simulation, dict):
            simulation.setdefault("enabled", False)
            simulation.setdefault("profile", "dbc_rx_sim")
            simulation.setdefault("default_period_ms", 100)
            simulation.setdefault("random_seed", 1234)
            simulation.setdefault("messages", [])
    return data


def load_can_routing_config(artefact_dir: Path) -> dict[str, Any]:
    data = _load_artifact(
        artefact_dir / "can_routing_config.toml",
        default_factory=default_can_routing_config,
    )
    schema = data.setdefault("schema", {})
    data.setdefault("rx_routes", [])
    data.setdefault("tx_allow", [])
    if not schema.get("config_hash"):
        schema["config_hash"] = data.get("_artifact_hash", "")
    return data


def load_can_artifact_bundle(artefact_dir: Path) -> dict[str, Any]:
    signal_catalog = load_can_signal_catalog(artefact_dir)
    can_config = load_can_config(artefact_dir)
    routing_config = load_can_routing_config(artefact_dir)
    hashes = {
        "signal_catalog_hash": signal_catalog.get("_artifact_hash", ""),
        "can_config_hash": can_config.get("_artifact_hash", ""),
        "routing_config_hash": routing_config.get("_artifact_hash", ""),
    }
    local_node = (
        ((can_config.get("can") or {}).get("local_node") or {}).get("name")
        or ((signal_catalog.get("schema") or {}).get("local_node") or "")
    )
    return {
        "signal_catalog": signal_catalog,
        "can_config": can_config,
        "routing_config": routing_config,
        "hashes": hashes,
        "local_node": str(local_node),
    }


def _load_artifact(path: Path, *, default_factory) -> dict[str, Any]:
    if path.exists():
        data = simple_toml.load(path)
        content_hash = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
        normalized = _clone_mapping(data)
    else:
        normalized = default_factory()
        content_hash = "default"
    normalized["_artifact_path"] = str(path)
    normalized["_artifact_exists"] = path.exists()
    normalized["_artifact_hash"] = content_hash
    return normalized


def _clone_mapping(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _clone_mapping(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_clone_mapping(item) for item in value]
    return value
