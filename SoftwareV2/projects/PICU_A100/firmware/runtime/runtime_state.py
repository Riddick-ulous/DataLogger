from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Any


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

DEFAULT_STATE: Dict[str, Any] = {
    "boot_mode_request": False,
    "boot_mode_active": False,
    "log_state": "idle",
    "logging_enabled": False,
    "last_logfile": "",
    "resume_pending": False,
}


def _state_path(device_root: Path) -> Path:
    return device_root / "state" / "runtime_state.toml"


def load_runtime_state(device_root: Path) -> Dict[str, Any]:
    path = _state_path(device_root)
    if not path.exists():
        return DEFAULT_STATE.copy()
    data = simple_toml.load(path)
    runtime = data.get("runtime", {})
    merged = DEFAULT_STATE.copy()
    merged.update(runtime)
    return merged


def _format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return f'"{str(value)}"'


def save_runtime_state(device_root: Path, state: Dict[str, Any]) -> None:
    path = _state_path(device_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["[runtime]"]
    for key, value in state.items():
        lines.append(f"{key} = {_format_value(value)}")
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def update_runtime_state(device_root: Path, **changes: Any) -> Dict[str, Any]:
    state = load_runtime_state(device_root)
    state.update(changes)
    save_runtime_state(device_root, state)
    return state
