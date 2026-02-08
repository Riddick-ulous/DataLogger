#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from config_loader import load_sysadmin_config  # type: ignore
from findsys_helpers import load_registry_entries, resolve_path, _send_heartbeat  # type: ignore
from session_state import DEFAULT_SESSIONS_FILE, get_session  # type: ignore
from findsys import find_device  # type: ignore


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def _select_entry(registry_path: Path, alias: str) -> tuple[str, dict]:
    entry = find_device(registry_path, alias)
    if entry:
        device_id = entry.get("device_id", alias)
        return device_id, entry
    entries = load_registry_entries(registry_path)
    for item in entries:
        if (item.get("alias") or "").lower() == alias.lower():
            return item.get("device_id", alias), item
        if (item.get("device_id") or "").lower() == alias.lower():
            return item.get("device_id", alias), item
    raise SystemExit(f"Device '{alias}' not found in {registry_path}")


def run_loop(
    *,
    device_alias: str,
    registry_path: Path,
    sessions_path: Path,
    interval: float,
    max_failures: int | None,
) -> None:
    failures = 0
    while True:
        device_id, entry = _select_entry(registry_path, device_alias)
        session = get_session(device_id, sessions_path)
        if not session:
            raise SystemExit(f"No active session for {device_id}. Run device_control.py connect --device {device_alias} first.")
        ok, error, (host, port) = _send_heartbeat(entry, session, source="heartbeat_tester")
        if ok:
            print(f"{_timestamp()} heartbeat ok via {host}:{port}")
            failures = 0
        else:
            failures += 1
            detail = f"{error}" if error else "unknown error"
            print(f"{_timestamp()} heartbeat FAILED via {host}:{port} ({detail})")
            if max_failures and failures >= max_failures:
                print(f"Aborting after {failures} consecutive failures")
                return
        time.sleep(max(interval, 0.25))


def main() -> None:
    parser = argparse.ArgumentParser(description="Continuously send heartbeat packets to a device for debugging.")
    parser.add_argument("--device", required=True, help="Device alias/ID as shown in the FindSys registry.")
    parser.add_argument("--registry", type=Path, help="Path to findsys_devices.toml (defaults to sysadmin config).")
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--interval", type=float, default=1.0, help="Seconds between heartbeat attempts (default 1s).")
    parser.add_argument("--max-failures", type=int, help="Stop after N consecutive failures (default: keep running).")
    args = parser.parse_args()

    cfg = load_sysadmin_config()
    registry_path = resolve_path(args.registry or Path(cfg["paths"]["registry"]))
    sessions_path = args.sessions_file if args.sessions_file.is_absolute() else Path.cwd() / args.sessions_file

    try:
        run_loop(
            device_alias=args.device,
            registry_path=registry_path,
            sessions_path=sessions_path,
            interval=args.interval,
            max_failures=args.max_failures,
        )
    except KeyboardInterrupt:
        print("\n[info] heartbeat tester stopped by user")


if __name__ == "__main__":
    main()
