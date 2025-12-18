from __future__ import annotations

import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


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


def _hardconfig_path(device_root: Path) -> Path:
    return device_root / "state" / "hardconfig.toml"


def _connections_path(device_root: Path) -> Path:
    return device_root / "state" / "connections.toml"


def load_hardconfig(device_root: Path) -> Dict[str, Any]:
    path = _hardconfig_path(device_root)
    if not path.exists():
        raise FileNotFoundError(f"hardconfig missing at {path}")
    return simple_toml.load(path)


def _default_connections(slots: List[dict]) -> Dict[int, dict]:
    default = {}
    for slot in slots:
        slot_id = int(slot["id"])
        default[slot_id] = {
            "occupied": False,
            "client_id": "",
            "session_token": "",
            "updated": "",
        }
    return default


def load_connections(device_root: Path, hardconfig: Optional[Dict[str, Any]] = None) -> Dict[int, dict]:
    hardconfig = hardconfig or load_hardconfig(device_root)
    slots = hardconfig.get("slots", [])
    base = _default_connections(slots)
    path = _connections_path(device_root)
    if not path.exists():
        return base
    data = simple_toml.load(path)
    for entry in data.get("slots", []):
        slot_id = int(entry.get("id"))
        if slot_id in base:
            base[slot_id].update(
                {
                    "occupied": bool(entry.get("occupied", False)),
                    "client_id": entry.get("client_id", ""),
                    "session_token": entry.get("session_token", ""),
                    "updated": entry.get("updated", ""),
                }
            )
    return base


def save_connections(device_root: Path, connections: Dict[int, dict]) -> None:
    path = _connections_path(device_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    for slot_id, info in sorted(connections.items()):
        lines.append("[[slots]]")
        lines.append(f"id = {slot_id}")
        lines.append(f"occupied = {'true' if info.get('occupied') else 'false'}")
        client_id = info.get("client_id", "")
        session_token = info.get("session_token", "")
        updated = info.get("updated", "")
        lines.append(f'client_id = "{client_id}"')
        lines.append(f'session_token = "{session_token}"')
        lines.append(f'updated = "{updated}"')
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def merged_slots(device_root: Path) -> List[dict]:
    hardconfig = load_hardconfig(device_root)
    connections = load_connections(device_root, hardconfig)
    merged: List[dict] = []
    for slot in hardconfig.get("slots", []):
        slot_id = int(slot["id"])
        info = connections.get(slot_id, {})
        merged.append(
            {
                "id": slot_id,
                "mode": slot.get("mode", "ro"),
                "label": slot.get("label", ""),
                "occupied": bool(info.get("occupied", False)),
                "client_id": info.get("client_id", ""),
                "session_token": info.get("session_token", ""),
                "updated": info.get("updated", ""),
            }
        )
    return merged


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def reserve_slot(device_root: Path, slot_id: int, client_id: str, key: str) -> dict:
    hardconfig = load_hardconfig(device_root)
    matches = [slot for slot in hardconfig.get("slots", []) if int(slot["id"]) == slot_id]
    if not matches:
        raise ValueError(f"slot {slot_id} not defined")
    slot = matches[0]
    expected_key = slot.get("key")
    if not expected_key or key != expected_key:
        raise ValueError("invalid slot key")
    connections = load_connections(device_root, hardconfig)
    info = connections.get(slot_id) or {}
    if info.get("occupied") and info.get("client_id") != client_id:
        raise ValueError(f"slot {slot_id} already in use by {info.get('client_id')}")
    token = uuid.uuid4().hex
    connections[slot_id] = {
        "occupied": True,
        "client_id": client_id,
        "session_token": token,
        "updated": _timestamp(),
    }
    save_connections(device_root, connections)
    return {
        "slot": slot_id,
        "mode": slot.get("mode", "ro"),
        "client_id": client_id,
        "session_token": token,
    }


def release_slot(device_root: Path, slot_id: int, session_token: str) -> None:
    connections = load_connections(device_root)
    info = connections.get(slot_id)
    if not info or not info.get("occupied"):
        return
    if info.get("session_token") != session_token:
        raise ValueError("session token mismatch")
    connections[slot_id] = {
        "occupied": False,
        "client_id": "",
        "session_token": "",
        "updated": _timestamp(),
    }
    save_connections(device_root, connections)


def validate_session(device_root: Path, slot_id: int, session_token: str) -> dict:
    connections = load_connections(device_root)
    info = connections.get(slot_id)
    if not info or not info.get("occupied"):
        raise ValueError("no active session for slot")
    if info.get("session_token") != session_token:
        raise ValueError("invalid session token")
    return info
