from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import simple_toml  # type: ignore
from sysadmin.scripts.log_utils import append_log_line  # type: ignore

REPO_ROOT = Path(__file__).resolve().parents[1]
LOG_PATH = REPO_ROOT / "sysadmin" / "state" / "sysadmin_debug.log"
_LOG_LOCK = threading.Lock()


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve_path(path: Optional[Path]) -> Optional[Path]:
    if path is None:
        return None
    return path if path.is_absolute() else Path.cwd() / path


def _summarize_slots(slots: list) -> dict:
    total = len(slots)
    occupied = []
    for slot in slots:
        if slot.get("occupied"):
            occupied.append(
                {
                    "id": slot.get("id"),
                    "client": slot.get("client_id"),
                    "updated": slot.get("updated"),
                }
            )
    return {
        "total": total,
        "occupied": occupied,
        "free": max(0, total - len(occupied)),
    }


def capture_registry_entry(registry_path: Optional[Path], alias_or_id: Optional[str]) -> Optional[dict]:
    registry_path = _resolve_path(registry_path)
    if not registry_path or not registry_path.exists() or not alias_or_id:
        return None
    try:
        data = simple_toml.load(registry_path)
    except Exception:
        return None
    slots_index = {}
    for slot in data.get("device_slots", []):
        dev = slot.get("device_id")
        if dev:
            slots_index.setdefault(dev, []).append(slot)
    target = alias_or_id.lower()
    for entry in data.get("devices", []):
        alias = (entry.get("alias") or "").lower()
        dev_id = (entry.get("device_id") or "").lower()
        if target in {alias, dev_id}:
            dev_slots = slots_index.get(entry.get("device_id"), [])
            return {
                "status": entry.get("status"),
                "runtime": entry.get("log_state"),
                "boot_active": entry.get("boot_mode_active"),
                "boot_request": entry.get("boot_mode_request"),
                "receiver_status": entry.get("receiver_status"),
                "last_seen": entry.get("last_seen"),
                "slot_summary": _summarize_slots(dev_slots),
            }
    return None


def capture_connections_state(device_root: Optional[Path]) -> Optional[dict]:
    device_root = _resolve_path(device_root)
    if not device_root:
        return None
    path = device_root / "state" / "connections.toml"
    if not path.exists():
        return None
    try:
        data = simple_toml.load(path)
    except Exception:
        return None
    slots = data.get("slots", [])
    return _summarize_slots(slots)


def log_event(event: str, **details) -> None:
    payload = {"ts": _timestamp(), "event": event}
    if details:
        payload.update(details)
    text = json.dumps(payload, ensure_ascii=True)
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with _LOG_LOCK:
        append_log_line(LOG_PATH, text, max_lines=1000, max_files=10)
