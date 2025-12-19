from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Optional

import simple_toml  # type: ignore

DEFAULT_KEYS_FILE = Path("sysadmin/state/device_keys.toml")
DEFAULT_SESSIONS_FILE = Path("sysadmin/state/device_sessions.toml")
SESSION_TIMEOUT_SECONDS = 10


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else Path.cwd() / path


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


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
    path = _resolve(sessions_path)
    if not path.exists():
        return {}
    data = simple_toml.load(path)
    sessions = {}
    for entry in data.get("sessions", []):
        device_id = entry.get("device_id")
        if device_id:
            if "timeout" not in entry:
                entry["timeout"] = SESSION_TIMEOUT_SECONDS
            sessions[device_id] = entry
    return sessions


def save_sessions(sessions: Dict[str, dict], sessions_path: Path = DEFAULT_SESSIONS_FILE) -> None:
    path = _resolve(sessions_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for device_id, entry in sessions.items():
        lines.append("[[sessions]]")
        lines.append(f'device_id = "{device_id}"')
        lines.append(f"slot = {entry.get('slot')}")
        lines.append(f'client_id = "{entry.get("client_id", "")}"')
        lines.append(f'session_token = "{entry.get("session_token", "")}"')
        updated = entry.get("updated", _timestamp())
        lines.append(f'updated = "{updated}"')
        timeout = entry.get("timeout", SESSION_TIMEOUT_SECONDS)
        lines.append(f"timeout = {timeout}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def get_session(device_id: str, sessions_path: Path = DEFAULT_SESSIONS_FILE) -> Optional[dict]:
    sessions = load_sessions(sessions_path)
    return sessions.get(device_id)


def set_session(device_id: str, session: dict, sessions_path: Path = DEFAULT_SESSIONS_FILE) -> None:
    sessions = load_sessions(sessions_path)
    sessions[device_id] = {
        "slot": int(session["slot"]),
        "client_id": session.get("client_id", ""),
        "session_token": session.get("session_token", ""),
        "updated": _timestamp(),
        "timeout": SESSION_TIMEOUT_SECONDS,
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
