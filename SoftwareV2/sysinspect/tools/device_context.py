from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from findsys_helpers import (
    load_registry_entries,
    prompt_for_device,
    start_findsys_monitor,
    start_session_watchdog,
)  # type: ignore
from session_state import (  # type: ignore
    DEFAULT_KEYS_FILE,
    find_key_entry,
    get_session,
    clear_session,
    set_session,
)
from device_control import resolve_endpoint, send_control_command  # type: ignore
from config_loader import load_sysadmin_config  # type: ignore

SYSINSPECT_STATE = REPO_ROOT / "sysinspect" / "state"
SYSINSPECT_STATE.mkdir(parents=True, exist_ok=True)
DEFAULT_SESSIONS_FILE = SYSINSPECT_STATE / "device_sessions.toml"


def _abs(path: Path) -> Path:
    return path if path.is_absolute() else Path.cwd() / path


def _get_optional_path(path: Optional[Path]) -> Optional[Path]:
    if path is None:
        return None
    return _abs(path)


def ensure_findsys(registry: Path, devices_dir: Optional[Path], *, sessions_path: Optional[Path] = None) -> None:
    """Ensure the FindSys monitor is running (spawns a detached console once)."""
    registry_abs = _abs(registry)
    start_findsys_monitor(registry_abs, _get_optional_path(devices_dir))
    session_file = _abs(sessions_path) if sessions_path else DEFAULT_SESSIONS_FILE
    start_session_watchdog(registry_abs, session_file)


def _entry_matches(entry: dict, alias_or_id: str) -> bool:
    alias = (entry.get("alias") or "").lower()
    device_id = (entry.get("device_id") or "").lower()
    target = alias_or_id.lower()
    return alias == target or device_id == target


def get_registry_entry(registry: Path, alias_or_id: str) -> Optional[dict]:
    registry = _abs(registry)
    for entry in load_registry_entries(registry):
        if _entry_matches(entry, alias_or_id):
            return entry
    return None


def pick_device(registry: Path, alias: Optional[str], allow_skip: bool = False) -> Tuple[Optional[str], Optional[dict]]:
    registry = _abs(registry)
    if alias:
        entry = get_registry_entry(registry, alias)
        if entry:
            return alias, entry
        print(f"[warn] Device '{alias}' not found in registry; showing available entries.")
    alias, entry = prompt_for_device(registry, allow_skip=allow_skip)
    if not alias or not entry:
        if allow_skip:
            return None, None
        raise SystemExit("No device selected.")
    return alias, entry


def derive_laplist_path(entry: dict) -> Path:
    root = entry.get("device_root")
    if not root:
        raise SystemExit("Selected device does not expose a device_root path; pass --laplist manually.")
    return Path(root) / "logs" / "laplist.toml"


def _send_heartbeat(host: str, port: int, session: dict) -> bool:
    try:
        send_control_command(
            host,
            port,
            "heartbeat",
            session=session,
            timeout=2.0,
            client_ts=datetime.now(timezone.utc).isoformat(),
            client_source="sysinspect",
        )
        return True
    except Exception:
        return False


def ensure_session(
    alias: str,
    registry: Path,
    *,
    sessions_file: Path = DEFAULT_SESSIONS_FILE,
    keys_file: Path = DEFAULT_KEYS_FILE,
    slot_override: Optional[int] = None,
    client_id_override: Optional[str] = None,
    allow_auto_connect: bool = True,
    default_host: Optional[str] = None,
    default_port: Optional[int] = None,
) -> Tuple[dict, str, int, str]:
    """
    Make sure a session is available for the selected device.
    Returns (session, host, port, device_id).
    """
    registry = _abs(registry)
    sessions_file = _abs(sessions_file)
    keys_file = _abs(keys_file)

    cfg = load_sysadmin_config()
    host_value = default_host or cfg["network"]["default_host"]
    port_value = default_port or int(cfg["network"]["control_port"])

    host, port, device_id = resolve_endpoint(
        device=alias,
        registry=registry,
        host=host_value,
        port=port_value,
    )
    if not device_id:
        raise SystemExit("Device alias did not resolve to a device_id.")
    session = get_session(device_id, sessions_file)
    if session:
        if not _send_heartbeat(host, port, session):
            clear_session(device_id, sessions_file)
            if not allow_auto_connect:
                raise SystemExit(f"Stored session for {device_id} expired. Connect first.")
        else:
            return session, host, port, device_id
    if not allow_auto_connect:
        raise SystemExit(f"No active session cached for {device_id}. Connect via sysadmin first.")

    key_entry = find_key_entry(device_id, keys_path=keys_file, slot=slot_override)
    if not key_entry:
        raise SystemExit(
            "No key entry available for the selected device. "
            "Add credentials to sysadmin/state/device_keys.toml or provide --slot/--client-id via device_control."
        )
    slot = slot_override if slot_override is not None else int(key_entry.get("slot", 0))
    client_id = client_id_override or key_entry.get("client_id") or "sysinspect"
    key = key_entry.get("key")
    if not key:
        raise SystemExit("Stored key entry is missing the 'key' field.")

    confirm = input(f"No session for {device_id}. Connect using slot {slot} as '{client_id}'? [Y/n]: ").strip().lower()
    if confirm and confirm not in {"y", "yes"}:
        raise SystemExit("Connection aborted by user.")
    response = send_control_command(
        host,
        port,
        "connect",
        slot=slot,
        key=key,
        client_id=client_id,
    )
    session = response.get("session")
    if not session:
        raise RuntimeError("Device did not return session information after connect.")
    set_session(
        device_id,
        session,
        sessions_file,
        host=host,
        port=port,
        alias=alias,
    )
    print(f"[sysinspect] Session established on slot {session['slot']} ({client_id}).")
    return session, host, port, device_id


__all__ = [
    "DEFAULT_KEYS_FILE",
    "DEFAULT_SESSIONS_FILE",
    "derive_laplist_path",
    "ensure_findsys",
    "ensure_session",
    "get_registry_entry",
    "pick_device",
]
