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
        },
        "paths": {
            "registry": "sysadmin/state/findsys_devices.toml",
        },
    }
    network = {**defaults["network"], **data.get("network", {})}
    paths = {**defaults["paths"], **data.get("paths", {})}
    paths["registry"] = str(_resolve_path(paths["registry"]))
    return {"network": network, "paths": paths}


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
        },
    }
    project = {**defaults["project"], **data.get("project", {})}
    network = {**defaults["network"], **data.get("network", {})}
    project["device_root"] = str(_resolve_path(project["device_root"]))
    return {"project": project, "network": network}
