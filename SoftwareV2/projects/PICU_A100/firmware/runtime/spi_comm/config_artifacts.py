from __future__ import annotations

import sys
import hashlib
from pathlib import Path
from typing import Mapping

RUNTIME_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = RUNTIME_ROOT.parents[3]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore


DEFAULT_STM_TELEMETRY_CHANNELS = [
    {"channel": "adc0", "parameter": "pBrakeFront", "scale": 50.0, "offset": 0.0, "rate_hz": 50.0},
    {"channel": "adc1", "parameter": "pBrakeRear", "scale": 20.0, "offset": 0.0, "rate_hz": 50.0},
]

DEFAULT_CAN_CONFIG = {
    "enabled": True,
    "mode": "virtual",
    "channel": "vcan0",
    "frame_format": "can_fd",
    "allow_classic_can": True,
    "allow_can_fd": True,
    "rx_queue_size": 256,
    "tx_queue_size": 256,
    "batch_size": 32,
    "poll_hz": 100,
    "overflow_policy_rx": "drop_oldest",
    "overflow_policy_tx": "drop_newest",
    "loopback_enabled": False,
    "log_enabled": True,
    "log_max_file_size": 10 * 1024 * 1024,
    "log_max_files": 5,
    "fd": {
        "enabled": True,
        "max_payload_bytes": 64,
        "default_brs": True,
        "default_esi": False,
        "nominal_bitrate": 500000,
        "data_bitrate": 2000000,
    },
    "sim_node": {
        "enabled": False,
        "name": "virtual_ecu_1",
        "random_seed": 1234,
        "jitter_ms": 0,
        "periodic_frames": [],
        "responses": [],
    },
}


def default_stm_io_config() -> dict:
    telemetry = {
        "enabled": True,
        "drain_interval_s": 0.1,
        "batch_size": 128,
        "channels": [dict(entry) for entry in DEFAULT_STM_TELEMETRY_CHANNELS],
    }
    return {
        "config_id": "default",
        "enabled": telemetry["enabled"],
        "drain_interval_s": telemetry["drain_interval_s"],
        "batch_size": telemetry["batch_size"],
        "channels": telemetry["channels"],
        "telemetry": telemetry,
        "can": _copy_config(DEFAULT_CAN_CONFIG),
    }


def load_stm_io_config(artefact_dir: Path) -> dict:
    path = artefact_dir / "stm_io_config.toml"
    if not path.exists():
        return default_stm_io_config()
    config_id = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    data = simple_toml.load(path)
    telemetry = ((data.get("stm") or {}).get("telemetry") or {})
    channels = telemetry.get("channels") or []
    normalized_channels = []
    for entry in channels:
        if not isinstance(entry, Mapping):
            continue
        channel = str(entry.get("channel", "")).strip()
        parameter = str(entry.get("parameter", "")).strip()
        if not channel or not parameter:
            continue
        normalized_channels.append(
            {
                "channel": channel,
                "parameter": parameter,
                "scale": float(entry.get("scale", 1.0)),
                "offset": float(entry.get("offset", 0.0)),
                "rate_hz": max(float(entry.get("rate_hz", 1.0)), 0.1),
            }
        )
    if not normalized_channels:
        normalized_channels = [dict(entry) for entry in DEFAULT_STM_TELEMETRY_CHANNELS]
    telemetry_config = {
        "enabled": bool(telemetry.get("enabled", True)),
        "drain_interval_s": float(telemetry.get("drain_interval_s", 0.1)),
        "batch_size": int(telemetry.get("batch_size", 128)),
        "channels": normalized_channels,
    }
    can_config = _parse_can_config(((data.get("stm") or {}).get("can") or {}), config_id=config_id)
    return {
        "config_id": config_id,
        "enabled": telemetry_config["enabled"],
        "drain_interval_s": telemetry_config["drain_interval_s"],
        "batch_size": telemetry_config["batch_size"],
        "channels": telemetry_config["channels"],
        "telemetry": telemetry_config,
        "can": can_config,
    }


def _parse_can_config(raw: Mapping[str, object], *, config_id: str) -> dict:
    can = _copy_config(DEFAULT_CAN_CONFIG)
    for key in [
        "enabled",
        "mode",
        "channel",
        "frame_format",
        "allow_classic_can",
        "allow_can_fd",
        "rx_queue_size",
        "tx_queue_size",
        "batch_size",
        "poll_hz",
        "overflow_policy_rx",
        "overflow_policy_tx",
        "loopback_enabled",
        "log_enabled",
        "log_max_file_size",
        "log_max_files",
    ]:
        if key in raw:
            can[key] = raw[key]
    fd = raw.get("fd") if isinstance(raw.get("fd"), Mapping) else {}
    can["fd"].update(dict(fd))
    sim_node = raw.get("sim_node") if isinstance(raw.get("sim_node"), Mapping) else {}
    can["sim_node"].update(dict(sim_node))
    can["enabled"] = bool(can["enabled"])
    can["allow_classic_can"] = bool(can["allow_classic_can"])
    can["allow_can_fd"] = bool(can["allow_can_fd"])
    can["rx_queue_size"] = max(1, int(can["rx_queue_size"]))
    can["tx_queue_size"] = max(1, int(can["tx_queue_size"]))
    can["batch_size"] = max(1, int(can["batch_size"]))
    can["poll_hz"] = max(1, int(can["poll_hz"]))
    can["loopback_enabled"] = bool(can["loopback_enabled"])
    can["log_enabled"] = bool(can["log_enabled"])
    can["log_max_file_size"] = max(1024, int(can["log_max_file_size"]))
    can["log_max_files"] = max(0, int(can["log_max_files"]))
    can["config_id"] = config_id
    return can


def _copy_config(value):
    if isinstance(value, dict):
        return {key: _copy_config(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_copy_config(item) for item in value]
    return value
