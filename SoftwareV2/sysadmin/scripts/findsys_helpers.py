from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple

SCRIPT_PATH = Path(__file__).resolve()
SYSADMIN_ROOT = SCRIPT_PATH.parent.parent
REPO_ROOT = SYSADMIN_ROOT.parent
SYSADMIN_SCRIPTS = SYSADMIN_ROOT / "scripts"
DEFAULT_REGISTRY = REPO_ROOT / "sysadmin" / "state" / "findsys_devices.toml"
DEVICES_DIR = REPO_ROOT / "devices"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import simple_toml  # type: ignore
from session_state import (  # type: ignore
    DEFAULT_SESSIONS_FILE,
    clear_session,
    load_sessions,
    touch_session,
    decrement_session,
    store_foreign_slots,
)
from config_loader import load_sysadmin_config  # type: ignore
from sysadmin.debug_log import log_event  # type: ignore

_findsys_started = False
_session_watch_started = False
_sysadmin_cfg = load_sysadmin_config()
_DEFAULT_HOST = _sysadmin_cfg["network"]["default_host"]
_DEFAULT_PORT = int(_sysadmin_cfg["network"]["control_port"])


def resolve_path(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


def _registry_recent(path: Path, freshness: float = 2.5) -> bool:
    if not path.exists():
        return False
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return False
    return (time.time() - mtime) < freshness


def start_findsys_monitor(output_path: Path, devices_dir: Optional[Path] = None, force: bool = False) -> None:
    """Launch the findsys monitor once per session (unless a recent instance is already updating the registry)."""
    global _findsys_started
    output_path = resolve_path(output_path)
    if _findsys_started and not force:
        return
    if not force and _registry_recent(output_path):
        # Registry is being updated right now -> assume another monitor instance is alive.
        return
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "findsys.py"),
        "--output",
        str(output_path),
    ]
    if devices_dir:
        cmd.extend(["--devices-dir", str(resolve_path(devices_dir))])
    creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.name == "nt" else 0
    subprocess.Popen(cmd, creationflags=creationflags)
    _findsys_started = True


def load_registry_entries(registry_path: Path) -> List[dict]:
    """Load device entries from the shared registry."""
    registry_path = resolve_path(registry_path)
    if not registry_path.exists():
        return []
    data = simple_toml.load(registry_path)
    devices = data.get("devices", [])
    slot_map: dict[str, List[dict]] = {}
    for slot in data.get("device_slots", []):
        device_id = slot.get("device_id")
        if not device_id:
            continue
        slot_copy = dict(slot)
        slot_copy.pop("device_id", None)
        slot_map.setdefault(device_id, []).append(slot_copy)
    for entry in devices:
        dev_id = entry.get("device_id")
        if dev_id and dev_id in slot_map:
            entry["slots"] = slot_map[dev_id]
    return devices


def _log_watchdog_event(device_id: str, event: str, session: Optional[dict], *, reason: Optional[str] = None) -> None:
    payload = {"device_id": device_id}
    if session:
        payload.update(
            {
                "slot": session.get("slot"),
                "client_id": session.get("client_id"),
            }
        )
    if reason:
        payload["reason"] = reason
    try:
        log_event(event, **payload)
    except Exception:
        pass


def _resolve_endpoint(entry: Optional[dict], session: Optional[dict]) -> tuple[str, int]:
    host = None
    port = None
    if entry:
        host = entry.get("ip") or entry.get("host_ip")
        port = entry.get("port")
    if (not host or host in {"n/a", ""}) and session:
        host = session.get("host")
    if (not port or port == "n/a") and session:
        port = session.get("port")
    host = host or _DEFAULT_HOST
    try:
        port_value = int(port) if port is not None else _DEFAULT_PORT
    except Exception:
        port_value = _DEFAULT_PORT
    return host, port_value


def _send_heartbeat(
    entry: Optional[dict],
    session: dict,
    *,
    source: str = "watchdog",
    timeout: float = 2.0,
) -> tuple[bool, Optional[str], tuple[str, int]]:
    host, port = _resolve_endpoint(entry, session)
    slot = session.get("slot")
    token = session.get("session_token")
    if slot is None or not token:
        return False, "missing slot/token", (host, port)
    header = {
        "command": "control",
        "action": "heartbeat",
        "session_slot": slot,
        "session_token": token,
        "client_ts": datetime.now(timezone.utc).isoformat(),
        "client_source": source,
    }
    attempts = 1
    last_error = None
    for _ in range(attempts):
        try:
            with socket.create_connection((host, port), timeout=timeout) as sock:
                with sock.makefile("rb") as fp:
                    sock.sendall(json.dumps(header).encode("utf-8") + b"\n")
                    response_line = fp.readline()
        except OSError as exc:
            last_error = f"socket error: {exc}"
            continue
        if not response_line:
            last_error = "no response"
            continue
        try:
            payload = json.loads(response_line.decode("utf-8"))
        except json.JSONDecodeError:
            last_error = "invalid response"
            continue
        if payload.get("status") != "ok":
            last_error = payload.get("message", "device rejected heartbeat")
            continue
        return True, None, (host, port)
    return False, last_error or "heartbeat attempt failed", (host, port)


def _session_age_seconds(session: dict) -> Optional[float]:
    stamp = session.get("updated")
    if not stamp:
        return None
    try:
        updated = datetime.fromisoformat(stamp)
    except ValueError:
        return None
    if updated.tzinfo is None:
        updated = updated.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    return max(0.0, (now - updated).total_seconds())


def start_session_watchdog(
    registry_path: Path,
    sessions_path: Optional[Path] = None,
    interval: float = 1.0,
    *,
    enabled: bool = True,
) -> None:
    """Background task that keeps session cache aligned with the registry."""
    global _session_watch_started
    if _session_watch_started or not enabled:
        return
    registry_path = resolve_path(registry_path)
    sessions_path = resolve_path(sessions_path or DEFAULT_SESSIONS_FILE)
    last_notice: Dict[str, str] = {}

    def _loop() -> None:
        while True:
            try:
                registry_fresh = _registry_recent(registry_path, freshness=5.0)
                entries = load_registry_entries(registry_path) if registry_fresh else []
                if registry_fresh:
                    store_foreign_slots(entries, sessions_path)
                entry_index: Dict[str, dict] = {}
                if registry_fresh:
                    for entry in entries:
                        device_id = (entry.get("device_id") or "").lower()
                        if device_id:
                            entry_index[device_id] = entry
                sessions = load_sessions(sessions_path)
                for device_id, session in list(sessions.items()):
                    key = device_id.lower()
                    entry = entry_index.get(key) if registry_fresh else None
                    reason = ""
                    heartbeat_ok, heartbeat_error, endpoint = _send_heartbeat(
                        entry,
                        session,
                        source="sysadmin_watchdog",
                    )
                    if not heartbeat_ok:
                        if entry:
                            host, port = endpoint
                            detail = f" {heartbeat_error}" if heartbeat_error else ""
                            reason = f"heartbeat failed via {host}:{port}{detail}"
                        elif registry_fresh:
                            reason = "device missing from registry"
                    elif registry_fresh and entry:
                        status = entry.get("receiver_status", "").lower()
                        if status not in {"online", "starting"}:
                            reason = f"receiver {status or 'offline'}"
                        else:
                            entry_slots = entry.get("slots", [])
                            slot_id = session.get("slot")
                            expected = (session.get("client_id") or "").lower()
                            match = False
                            takeover_desc = ""
                            for slot in entry_slots:
                                if int(slot.get("id", -1)) == int(slot_id):
                                    if slot.get("occupied"):
                                        current_client = (slot.get("client_id") or "").lower()
                                        if not expected or expected == current_client:
                                            match = True
                                        else:
                                            takeover_desc = slot.get("client_id") or "unknown"
                                    break
                            if not match:
                                reason = f"slot {slot_id} released"
                                if takeover_desc:
                                    reason = f"slot {slot_id} now used by {takeover_desc}"
                    age = _session_age_seconds(session)
                    previous = last_notice.get(device_id)
                    if reason:
                        if previous != reason:
                            _log_watchdog_event(device_id, "watchdog_warning", session, reason=reason)
                            last_notice[device_id] = reason
                    else:
                        if previous:
                            _log_watchdog_event(device_id, "watchdog_recovered", session)
                            last_notice.pop(device_id, None)
                    if reason:
                        if age is not None and age < 10:
                            continue
                        remaining = decrement_session(device_id, sessions_path)
                        if remaining is not None and remaining <= 0:
                            _log_watchdog_event(device_id, "watchdog_disconnect", session, reason=reason)
                            clear_session(device_id, sessions_path)
                            print(f"[warn] connection to {device_id} lost ({reason})")
                        else:
                            last_notice[device_id] = reason
                        continue
                    touch_session(device_id, sessions_path)
                    last_notice.pop(device_id, None)
            except Exception:
                pass
            time.sleep(max(interval, 0.5))

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()
    _session_watch_started = True


def summarize_slots(slots: List[dict]) -> str:
    if not slots:
        return "n/a"
    free = sum(1 for slot in slots if not slot.get("occupied"))
    total = len(slots)
    in_use = []
    for slot in slots:
        if slot.get("occupied"):
            label = slot.get("label") or f"slot{slot.get('id')}"
            client = slot.get("client_id", "unknown")
            in_use.append(f"{label}->{client}")
    text = f"{free}/{total} free"
    if in_use:
        text += f" (in use: {', '.join(in_use)})"
    return text


def prompt_for_device(registry_path: Path, allow_skip: bool = False) -> Tuple[Optional[str], Optional[dict]]:
    entries = load_registry_entries(registry_path)
    if not entries:
        print(f"[warn] no devices found in {resolve_path(registry_path)}")
        return None, None
    print("\nAvailable devices:")
    for idx, entry in enumerate(entries, 1):
        alias = entry.get("alias", entry.get("device_id", f"device{idx}"))
        runtime = entry.get("log_state", "unknown")
        boot = "BOOT" if entry.get("boot_mode_active") else ("REQ" if entry.get("boot_mode_request") else runtime.upper())
        slots = summarize_slots(entry.get("slots", []))
        stm = ""
        if entry.get("stm_available"):
            stm = " stm=available"
        print(f"{idx}. {alias} ({entry.get('ip','n/a')}:{entry.get('port',9030)}) runtime={runtime} boot={boot} slots={slots}{stm}")
    prompt = "Select device [1]: " if not allow_skip else "Select device [Enter to skip]: "
    choice = input(prompt).strip()
    if allow_skip and not choice:
        return None, None
    idx = int(choice) - 1 if choice else 0
    idx = max(0, min(idx, len(entries) - 1))
    entry = entries[idx]
    alias = entry.get("alias") or entry.get("device_id")
    return alias, entry


def resolve_device_root(alias: str) -> Path:
    return DEVICES_DIR / alias
