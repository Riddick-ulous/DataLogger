from __future__ import annotations

import sys
import threading
import time
import uuid
from datetime import datetime, timezone, timedelta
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

MAX_CONNECTIONS_BYTES = 512 * 1024
MIN_SESSION_TOUCH_INTERVAL_S = 0.5
_CONNECTIONS_LOCK = threading.RLock()


def _unescape_toml_string(value: str) -> str:
    if not value:
        return value
    text = value.replace("\\\\", "\\")
    return text.replace('\\"', '"')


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
            "layout_path": "",
            "layout_id": "",
            "layout_page": "",
        }
    return default


def _archive_corrupt_connections(path: Path, device_root: Path, reason: str) -> None:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = device_root / "state" / "system_logs"
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"connections_corrupt_{stamp}.toml"
    try:
        path.replace(target)
    except Exception:
        try:
            data = path.read_text(encoding="utf-8", errors="ignore")
            target.write_text(data, encoding="utf-8")
            path.unlink(missing_ok=True)  # type: ignore[arg-type]
        except Exception:
            pass


def load_connections(device_root: Path, hardconfig: Optional[Dict[str, Any]] = None) -> Dict[int, dict]:
    with _CONNECTIONS_LOCK:
        hardconfig = hardconfig or load_hardconfig(device_root)
        slots = hardconfig.get("slots", [])
        base = _default_connections(slots)
        path = _connections_path(device_root)
        if not path.exists():
            return base
        try:
            if path.stat().st_size > MAX_CONNECTIONS_BYTES:
                _archive_corrupt_connections(path, device_root, "oversize")
                save_connections(device_root, base)
                return base
        except Exception:
            pass
        try:
            data = simple_toml.load(path)
        except Exception:
            _archive_corrupt_connections(path, device_root, "parse_error")
            save_connections(device_root, base)
            return base
        for entry in data.get("slots", []):
            slot_id = int(entry.get("id"))
            if slot_id in base:
                layout_path = entry.get("layout_path", "")
                if isinstance(layout_path, str):
                    layout_path = _unescape_toml_string(layout_path)
                base[slot_id].update(
                    {
                        "occupied": bool(entry.get("occupied", False)),
                        "client_id": entry.get("client_id", ""),
                        "session_token": entry.get("session_token", ""),
                        "updated": entry.get("updated", ""),
                        "layout_path": layout_path,
                        "layout_id": entry.get("layout_id", ""),
                        "layout_page": entry.get("layout_page", ""),
                    }
                )
        return base


def save_connections(device_root: Path, connections: Dict[int, dict]) -> None:
    with _CONNECTIONS_LOCK:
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
            layout_path = info.get("layout_path", "")
            if layout_path:
                escaped = layout_path.replace("\\", "\\\\")
                lines.append(f'layout_path = "{escaped}"')
            layout_id = info.get("layout_id", "")
            if layout_id:
                lines.append(f'layout_id = "{layout_id}"')
            layout_page = info.get("layout_page", "")
            if layout_page:
                lines.append(f'layout_page = "{layout_page}"')
            lines.append("")
        payload = "\n".join(lines)
        last_error: Optional[Exception] = None
        for _attempt in range(5):
            tmp_path = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
            try:
                tmp_path.write_text(payload, encoding="utf-8")
                tmp_path.replace(path)
                return
            except Exception as exc:
                last_error = exc
                try:
                    tmp_path.unlink(missing_ok=True)  # type: ignore[arg-type]
                except Exception:
                    pass
                time.sleep(0.02)
        if last_error:
            raise last_error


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


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp() -> str:
    return _now().isoformat()


def expire_sessions(device_root: Path, timeout_seconds: float = 10.0) -> bool:
    """Release slots that have not sent a heartbeat within the timeout."""
    with _CONNECTIONS_LOCK:
        connections = load_connections(device_root)
        if not connections:
            return False
        now = _now()
        changed = False
        for slot_id, info in connections.items():
            if not info.get("occupied"):
                continue
            updated = info.get("updated")
            expired = False
            if updated:
                try:
                    stamp = datetime.fromisoformat(updated)
                except ValueError:
                    expired = True
                else:
                    if (now - stamp) > timedelta(seconds=timeout_seconds):
                        expired = True
            else:
                expired = True
            if expired:
                connections[slot_id] = {
                    "occupied": False,
                    "client_id": "",
                    "session_token": "",
                    "updated": _timestamp(),
                    "layout_path": "",
                    "layout_id": "",
                    "layout_page": "",
                }
                changed = True
        if changed:
            save_connections(device_root, connections)
        return changed


def reserve_slot(device_root: Path, slot_id: int, client_id: str, key: str) -> dict:
    with _CONNECTIONS_LOCK:
        expire_sessions(device_root)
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
            "layout_path": "",
            "layout_id": "",
            "layout_page": "",
        }
        save_connections(device_root, connections)
        return {
            "slot": slot_id,
            "mode": slot.get("mode", "ro"),
            "client_id": client_id,
            "session_token": token,
        }


def release_slot(device_root: Path, slot_id: int, session_token: str) -> None:
    with _CONNECTIONS_LOCK:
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
            "layout_path": "",
            "layout_id": "",
            "layout_page": "",
        }
        save_connections(device_root, connections)


def validate_session(device_root: Path, slot_id: int, session_token: str, *, timeout_seconds: float = 10.0) -> dict:
    with _CONNECTIONS_LOCK:
        expire_sessions(device_root, timeout_seconds=timeout_seconds)
        connections = load_connections(device_root)
        info = connections.get(slot_id)
        if not info or not info.get("occupied"):
            raise ValueError("no active session for slot")
        if info.get("session_token") != session_token:
            raise ValueError("invalid session token")
        now = _now()
        should_touch = True
        updated = info.get("updated")
        if updated:
            try:
                stamp = datetime.fromisoformat(updated)
                should_touch = (now - stamp) >= timedelta(seconds=MIN_SESSION_TOUCH_INTERVAL_S)
            except ValueError:
                should_touch = True
        if should_touch:
            info["updated"] = now.isoformat()
            connections[slot_id] = info
            save_connections(device_root, connections)
        return dict(info)


def update_slot_layout(
    device_root: Path,
    slot_id: int,
    *,
    layout_path: str,
    layout_id: str = "",
    layout_page: str = "",
) -> None:
    with _CONNECTIONS_LOCK:
        connections = load_connections(device_root)
        info = connections.get(slot_id)
        if not info:
            return
        info["layout_path"] = layout_path
        info["layout_id"] = layout_id
        info["layout_page"] = layout_page
        connections[slot_id] = info
        save_connections(device_root, connections)
