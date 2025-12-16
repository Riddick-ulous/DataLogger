from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Dict, Tuple


def _detect_repo_root(script_path: Path) -> Path:
    for parent in script_path.parents:
        if (parent / "sysadmin").is_dir():
            return parent
    return script_path.parents[2]


SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = _detect_repo_root(SCRIPT_PATH)
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore


def _network_file(device_root: Path) -> Path:
    return device_root / "state" / "network.toml"


def load_device_info(device_root: Path) -> dict:
    info_path = device_root / "state" / "device_info.json"
    if not info_path.exists():
        return {}
    return json.loads(info_path.read_text(encoding="utf-8"))


def load_network_info(device_root: Path) -> dict:
    path = _network_file(device_root)
    if not path.exists():
        return {}
    data = simple_toml.load(path)
    if "network" in data:
        return data["network"]
    return data


def _format_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return f'"{str(value)}"'


def write_network_info(device_root: Path, config: Dict[str, object]) -> None:
    path = _network_file(device_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["[network]"]
    for key, value in config.items():
        lines.append(f"{key} = {_format_value(value)}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def update_network_info(device_root: Path, **changes) -> dict:
    config = load_network_info(device_root)
    config.update(changes)
    write_network_info(device_root, config)
    return config
