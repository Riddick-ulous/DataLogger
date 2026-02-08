from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional
import sys

SCRIPT_PATH = Path(__file__).resolve()
SYSADMIN_DIR = SCRIPT_PATH.parent
if str(SYSADMIN_DIR) not in sys.path:
    sys.path.append(str(SYSADMIN_DIR))

import simple_toml  # type: ignore
from config_loader import load_sysadmin_config  # type: ignore

DEFAULT_KEYS_FILE = Path("sysadmin/state/device_keys.toml")
DEFAULT_SESSIONS_FILE = Path("sysadmin/state/device_sessions.toml")
_SYSADMIN_CFG = load_sysadmin_config()
SESSION_TIMEOUT_SECONDS = int(_SYSADMIN_CFG["network"].get("session_timeout_s", 10))


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else Path.cwd() / path


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _load_raw(path: Path) -> dict:
    path = _resolve(path)
    if not path.exists():
        return {}
    return simple_toml.load(path)


def _write_file(path: Path, sessions: Dict[str, dict], foreign: list) -> None:
    path = _resolve(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for device_id in sorted(sessions.keys()):
        entry = sessions[device_id]
        lines.append("[[sessions]]")
        lines.append(f'device_id = "{device_id}"')
        lines.append(f"slot = {entry.get('slot')}")
        lines.append(f'client_id = "{entry.get("client_id", "")}"')
        lines.append(f'session_token = "{entry.get("session_token", "")}"')
        updated = entry.get("updated", _timestamp())
        lines.append(f'updated = "{updated}"')
        timeout = entry.get("timeout", SESSION_TIMEOUT_SECONDS)
        lines.append(f"timeout = {timeout}")
        host = entry.get("host")
        if host:
            lines.append(f'host = "{host}"')
        port = entry.get("port")
        if port:
            lines.append(f"port = {int(port)}")
        alias = entry.get("alias")
        if alias:
            lines.append(f'alias = "{alias}"')
        lines.append("")
    for entry in sorted(foreign, key=lambda item: (item.get("device_id", ""), int(item.get("slot", -1)))):
        device_id = entry.get("device_id")
        slot = entry.get("slot")
        if not device_id or slot is None:
            continue
        lines.append("[[foreign_slots]]")
        lines.append(f'device_id = "{device_id}"')
        lines.append(f"slot = {int(slot)}")
        client_id = entry.get("client_id", "")
        lines.append(f'client_id = "{client_id}"')
        label = entry.get("label")
        if label:
            lines.append(f'label = "{label}"')
        alias = entry.get("alias")
        if alias:
            lines.append(f'alias = "{alias}"')
        source = entry.get("source")
        if source:
            lines.append(f'source = "{source}"')
        updated = entry.get("updated")
        if updated:
            lines.append(f'updated = "{updated}"')
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def _parse_sessions(raw_sessions: list) -> Dict[str, dict]:
    sessions: Dict[str, dict] = {}
    for entry in raw_sessions:
        device_id = entry.get("device_id")
        if not device_id:
            continue
        data = dict(entry)
        if "timeout" not in data:
            data["timeout"] = SESSION_TIMEOUT_SECONDS
        port = data.get("port")
        if port not in (None, "", "n/a"):
            try:
                data["port"] = int(port)
            except Exception:
                data["port"] = None
        sessions[device_id] = data
    return sessions


def load_key_entries(keys_path: Path) -> list:
    path = _resolve(keys_path)
    if not path.exists():
        return []
    data = simple_toml.load(path)
    return data.get("devices", [])


def find_key_entry(device_id: str, *, keys_path: Path = DEFAULT_KEYS_FILE, slot: Optional[int] = None) -> Optional[dict]:
    entries = load_key_entries(keys_path)
    for entry in entries:
        if entry.get("device_id") != device_id:
            continue
        if slot is not None and int(entry.get("slot")) != slot:
            continue
        return entry
    return None


def load_sessions(sessions_path: Path = DEFAULT_SESSIONS_FILE) -> Dict[str, dict]:
    raw = _load_raw(sessions_path)
    return _parse_sessions(raw.get("sessions", []))


def save_sessions(sessions: Dict[str, dict], sessions_path: Path = DEFAULT_SESSIONS_FILE) -> None:
    raw = _load_raw(sessions_path)
    foreign = raw.get("foreign_slots", [])
    _write_file(sessions_path, sessions, foreign)


def get_session(device_id: str, sessions_path: Path = DEFAULT_SESSIONS_FILE) -> Optional[dict]:
    sessions = load_sessions(sessions_path)
    return sessions.get(device_id)


def set_session(
    device_id: str,
    session: dict,
    sessions_path: Path = DEFAULT_SESSIONS_FILE,
    *,
    host: Optional[str] = None,
    port: Optional[int] = None,
    alias: Optional[str] = None,
) -> None:
    sessions = load_sessions(sessions_path)
    sessions[device_id] = {
        "slot": int(session["slot"]),
        "client_id": session.get("client_id", ""),
        "session_token": session.get("session_token", ""),
        "updated": _timestamp(),
        "timeout": SESSION_TIMEOUT_SECONDS,
        "host": host or session.get("host"),
        "port": port or session.get("port"),
        "alias": alias or session.get("alias"),
    }
    save_sessions(sessions, sessions_path)


def clear_session(device_id: str, sessions_path: Path = DEFAULT_SESSIONS_FILE) -> None:
    sessions = load_sessions(sessions_path)
    if device_id in sessions:
        del sessions[device_id]
    save_sessions(sessions, sessions_path)


def touch_session(device_id: str, sessions_path: Path = DEFAULT_SESSIONS_FILE) -> None:
    sessions = load_sessions(sessions_path)
    entry = sessions.get(device_id)
    if not entry:
        return
    entry["updated"] = _timestamp()
    entry["timeout"] = SESSION_TIMEOUT_SECONDS
    sessions[device_id] = entry
    save_sessions(sessions, sessions_path)


def decrement_session(device_id: str, sessions_path: Path = DEFAULT_SESSIONS_FILE, amount: int = 1) -> Optional[int]:
    sessions = load_sessions(sessions_path)
    entry = sessions.get(device_id)
    if not entry:
        return None
    timeout = entry.get("timeout", SESSION_TIMEOUT_SECONDS)
    timeout = max(0, timeout - max(1, amount))
    entry["timeout"] = timeout
    sessions[device_id] = entry
    save_sessions(sessions, sessions_path)
    return timeout


def load_foreign_slots(sessions_path: Path = DEFAULT_SESSIONS_FILE) -> Dict[str, list]:
    raw = _load_raw(sessions_path)
    result: Dict[str, list] = {}
    for entry in raw.get("foreign_slots", []):
        device_id = (entry.get("device_id") or "").lower()
        if not device_id:
            continue
        result.setdefault(device_id, []).append(entry)
    return result


def store_foreign_slots(registry_entries: list, sessions_path: Path = DEFAULT_SESSIONS_FILE) -> None:
    raw_sessions = load_sessions(sessions_path)
    own_slots = set()
    for device_id, entry in raw_sessions.items():
        try:
            slot = int(entry.get("slot", -1))
        except Exception:
            continue
        own_slots.add((device_id.lower(), slot))
    foreign: list = []
    for entry in registry_entries:
        device_id = entry.get("device_id")
        if not device_id:
            continue
        alias = entry.get("alias", device_id)
        last_seen = entry.get("last_seen", _timestamp())
        for slot in entry.get("slots", []):
            try:
                slot_id = int(slot.get("id", -1))
            except Exception:
                continue
            if (device_id.lower(), slot_id) in own_slots:
                continue
            if not slot.get("occupied"):
                continue
            foreign.append(
                {
                    "device_id": device_id,
                    "slot": slot_id,
                    "client_id": slot.get("client_id", ""),
                    "label": slot.get("label", ""),
                    "mode": slot.get("mode", ""),
                    "alias": alias,
                    "source": entry.get("source", "registry"),
                    "updated": last_seen,
                }
            )
    _write_file(sessions_path, raw_sessions, foreign)
