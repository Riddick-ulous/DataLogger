#!/usr/bin/env python3
"""List lap entries from a device laplist."""
import argparse
from pathlib import Path

import laplist_utils
from device_context import (  # type: ignore
    DEFAULT_KEYS_FILE,
    DEFAULT_SESSIONS_FILE,
    derive_laplist_path,
    ensure_findsys,
    ensure_session,
    pick_device,
)
from config_loader import load_sysadmin_config  # type: ignore


def _abs(path: Path) -> Path:
    return path if path.is_absolute() else Path.cwd() / path


def main() -> None:
    parser = argparse.ArgumentParser(description="List logs known to a device")
    parser.add_argument("--device", help="Device alias from FindSys (omit to select interactively)")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--devices-dir", type=Path, help="Optional sandbox path for FindSys (local discovery)")
    parser.add_argument("--laplist", type=Path, help="Override laplist path (default from device entry)")
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--keys-file", type=Path, default=DEFAULT_KEYS_FILE)
    parser.add_argument("--slot", type=int, help="Slot to reserve when auto-connecting")
    parser.add_argument("--client-id", help="Client ID to use for auto-connect")
    parser.add_argument("--no-auto-connect", action="store_true", help="Require an existing session (no prompts)")
    parser.add_argument("--host", help="Fallback host if registry entry lacks IP")
    parser.add_argument("--port", type=int, help="Fallback port if registry entry lacks port")
    parser.add_argument("--clean-missing", action="store_true", help="Remove entries whose files are gone")
    args = parser.parse_args()

    config = load_sysadmin_config()
    registry_path = args.registry if args.registry else Path(config["paths"]["registry"])
    registry = registry_path if registry_path.is_absolute() else Path.cwd() / registry_path
    devices_dir = args.devices_dir if not args.devices_dir else (args.devices_dir if args.devices_dir.is_absolute() else Path.cwd() / args.devices_dir)
    ensure_findsys(registry, devices_dir, sessions_path=args.sessions_file)
    alias, entry = pick_device(registry, args.device)
    if not alias or not entry:
        print("[error] device selection required.")
        return

    laplist_path = args.laplist or derive_laplist_path(entry)
    laplist_path = _abs(laplist_path)
    sessions_file = _abs(args.sessions_file)
    keys_file = _abs(args.keys_file)

    fallback_host = args.host or config["network"]["default_host"]
    fallback_port = args.port or int(config["network"]["control_port"])

    ensure_session(
        alias,
        registry,
        sessions_file=sessions_file,
        keys_file=keys_file,
        slot_override=args.slot,
        client_id_override=args.client_id,
        allow_auto_connect=not args.no_auto_connect,
        default_host=fallback_host,
        default_port=fallback_port,
    )

    try:
        entries = laplist_utils.load_laplist(laplist_path)
    except FileNotFoundError as exc:
        print(f"[error] {exc}")
        return
    if not entries:
        print(f"No entries found in {laplist_path}")
        return

    if args.clean_missing:
        cleaned = [entry for entry in entries if Path(entry.get("path", "")).exists()]
        removed = len(entries) - len(cleaned)
        if removed:
            laplist_utils.save_laplist(cleaned, laplist_path)
            print(f"Removed {removed} missing entries from {laplist_path}")
        entries = cleaned
        if not entries:
            print("Laplist is empty after cleanup.")
            return

    print(f"Laplist: {laplist_path}")
    for idx, entry in enumerate(entries, start=1):
        print(f"{idx:>2}: {laplist_utils.format_entry(entry)}")


if __name__ == "__main__":
    main()
