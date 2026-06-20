from __future__ import annotations

from pathlib import Path
from typing import Dict, Optional

import simple_toml  # type: ignore

REPO_ROOT = Path(__file__).resolve().parent
SYSADMIN_STATE = REPO_ROOT / "sysadmin" / "state"

SYSADMIN_CONFIG_PATH = SYSADMIN_STATE / "sysadmin_config.toml"
FINDSYS_CONFIG_PATH = SYSADMIN_STATE / "findsys_config.toml"
_CACHE: Dict[Path, Dict] = {}


def _load_toml(path: Path) -> Dict:
    resolved = path.resolve()
    if resolved in _CACHE:
        return _CACHE[resolved]
    if not resolved.exists():
        data: Dict = {}
    else:
        data = simple_toml.load(resolved)
    _CACHE[resolved] = data
    return data


def _resolve_path(value: str | Path) -> Path:
    path = Path(value)
    return path if path.is_absolute() else REPO_ROOT / path


def load_sysadmin_config(path: Optional[Path] = None) -> Dict:
    config_path = path or SYSADMIN_CONFIG_PATH
    data = _load_toml(config_path)
    defaults = {
        "network": {
            "default_host": "127.0.0.1",
            "control_port": 9030,
            "discovery_address": "239.42.0.1",
            "discovery_port": 42042,
            "live_port": 9041,
            "live_enabled": False,
            "session_timeout_s": 10.0,
            "session_check_interval_s": 1.0,
        },
        "paths": {
            "registry": "sysadmin/state/findsys_devices.toml",
        },
        "project": {
            "name": "PICU_A100",
            "root": "projects/PICU_A100",
        },
        "layout": {
            "default_id": "sysadmin_default",
            "default_page": "overview",
        },
    }
    network = {**defaults["network"], **data.get("network", {})}
    paths = {**defaults["paths"], **data.get("paths", {})}
    paths["registry"] = str(_resolve_path(paths["registry"]))
    project_section = data.get("project", {})
    project_name = project_section.get("name", defaults["project"]["name"])
    project_root_value = project_section.get("root")
    if project_root_value:
        project_root = _resolve_path(project_root_value)
    else:
        project_root = _resolve_path(Path("projects") / project_name)
    project_cfg = {"name": project_name, "root": str(project_root)}
    layout_section = data.get("layout", {})
    layout_cfg = {
        "default_id": layout_section.get("default_id", defaults["layout"]["default_id"]),
        "default_page": layout_section.get("default_page", defaults["layout"]["default_page"]),
    }
    return {"network": network, "paths": paths, "project": project_cfg, "layout": layout_cfg}


def get_default_project_info() -> tuple[str, Path]:
    cfg = load_sysadmin_config()
    project = cfg.get("project", {})
    name = project.get("name", "PICU_A100")
    root_str = project.get("root", str(_resolve_path(Path("projects") / name)))
    root = Path(root_str)
    return name, root


def get_default_device_root() -> Path:
    _, project_root = get_default_project_info()
    project_cfg = load_project_config(project_root)
    return Path(project_cfg["project"]["device_root"])


def get_default_layout_info() -> tuple[str, str]:
    cfg = load_sysadmin_config()
    layout = cfg.get("layout", {})
    layout_id = layout.get("default_id", "sysadmin_default")
    page_id = layout.get("default_page", "overview")
    return layout_id, page_id


def load_findsys_config(path: Optional[Path] = None) -> Dict:
    config_path = path or FINDSYS_CONFIG_PATH
    data = _load_toml(config_path)
    defaults = {
        "listener": {
            "multicast": "239.42.0.1",
            "port": 42042,
            "registry": "sysadmin/state/findsys_devices.toml",
        }
    }
    listener = {**defaults["listener"], **data.get("listener", {})}
    listener["registry"] = str(_resolve_path(listener["registry"]))
    return {"listener": listener}


def load_project_config(project_root: Path) -> Dict:
    project_root = project_root if project_root.is_absolute() else REPO_ROOT / project_root
    data = _load_toml(project_root / "project.toml")
    defaults = {
        "project": {
            "name": project_root.name,
            "device_root": "devices/local-sim",
        },
        "network": {
            "default_host": "127.0.0.1",
            "control_port": 9030,
            "discovery_address": "239.42.0.1",
            "discovery_port": 42042,
            "live_port": 9041,
            "live_enabled": False,
            "session_timeout_s": 10.0,
            "session_check_interval_s": 1.0,
        },
        "spi_comm": {
            "enabled": False,
            "simulation_mode": False,
            "can_channel": "vcan0",
            "timeout_s": 1.0,
            "heartbeat_interval_s": 1.0,
            "boot_timeout_s": 2.0,
            "monitor_enabled": True,
            "monitor_log_lines": 1000,
            "monitor_log_files": 10,
            "monitor_log_max_bytes": 1048576,
            "monitor_clear_on_start": True,
            "spi0_speed_hz": 1_000_000,
            "spi1_speed_hz": 8_000_000,
            "spi2_speed_hz": 1_000_000,
            "spi0_device": "/dev/spidev0.0",
            "spi1_device": "/dev/spidev0.1",
            "spi2_device": "/dev/spidev0.2",
            "spi_mode": 0,
            "spi_bits_per_word": 8,
            "spi_bit_order": "msb",
            "spi_cs_polarity": "active_low",
        },
    }
    project = {**defaults["project"], **data.get("project", {})}
    network = {**defaults["network"], **data.get("network", {})}
    spi_comm = {**defaults["spi_comm"], **data.get("spi_comm", {})}
    project["device_root"] = str(_resolve_path(project["device_root"]))
    return {"project": project, "network": network, "spi_comm": spi_comm}
