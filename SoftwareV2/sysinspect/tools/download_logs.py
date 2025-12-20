#!/usr/bin/env python3
"""Download one or more logs from the firmware sandbox into sysinspect/logs."""
import argparse
import shutil
import sys
from pathlib import Path
from typing import Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
SYSINSPECT_ROOT = REPO_ROOT / "sysinspect"
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import laplist_utils
from device_control import send_control_command  # type: ignore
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


def choose_entries(entries: list[dict], mode: str) -> list[dict]:
    if mode == "latest":
        return entries[-1:] if entries else []
    if mode == "all":
        return entries
    print("Available logs:")
    for idx, entry in enumerate(entries, start=1):
        print(f"{idx:>2}: {laplist_utils.format_entry(entry)}")
    selection = input("Select entries (comma-separated indices): ").strip()
    if not selection:
        return []
    chosen = []
    for part in selection.replace(",", " ").split():
        try:
            idx = int(part)
        except ValueError:
            continue
        if 1 <= idx <= len(entries):
            chosen.append(entries[idx - 1])
    return chosen


def copy_log(entry: dict, destination: Path) -> None:
    src = Path(entry["path"])
    destination.mkdir(parents=True, exist_ok=True)
    dst = destination / src.name
    shutil.copy2(src, dst)
    json_src = src.with_suffix(".json")
    if json_src.exists():
        shutil.copy2(json_src, destination / json_src.name)
    print(f"Copied {src} -> {dst}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Download logs from the firmware sandbox")
    parser.add_argument("--device", help="Device alias from FindSys (omit to select interactively)")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--devices-dir", type=Path, help="Optional sandbox path for FindSys (local discovery)")
    parser.add_argument("--laplist", type=Path, help="Override laplist path (default from device entry)")
    parser.add_argument("--dest", type=Path, help="Destination directory (defaults to sysinspect/logs/<alias>)")
    parser.add_argument("--mode", choices=["prompt", "latest", "all"], default="prompt")
    parser.add_argument(
        "--no-control",
        action="store_true",
        help="Skip automatic pause/resume over the network (default: enabled)",
    )
    parser.add_argument("--control-host", help="Fallback host if registry lacks an IP")
    parser.add_argument("--control-port", type=int, help="Fallback port if registry lacks a port")
    parser.add_argument(
        "--sessions-file",
        type=Path,
        default=DEFAULT_SESSIONS_FILE,
        help="Session cache for control commands",
    )
    parser.add_argument("--keys-file", type=Path, default=DEFAULT_KEYS_FILE, help="Key store for auto-connect")
    parser.add_argument("--slot", type=int, help="Slot to reserve when auto-connecting")
    parser.add_argument("--client-id", help="Client ID to use during auto-connect")
    parser.add_argument("--no-auto-connect", action="store_true", help="Require an existing session (no prompts)")
    args = parser.parse_args()

    config = load_sysadmin_config()
    registry_value = args.registry if args.registry else Path(config["paths"]["registry"])
    registry = registry_value if registry_value.is_absolute() else Path.cwd() / registry_value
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
    dest_dir = _abs(args.dest) if args.dest else SYSINSPECT_ROOT / "logs" / alias

    fallback_host = args.control_host or config["network"]["default_host"]
    fallback_port = args.control_port or int(config["network"]["control_port"])

    session, host, port, device_id = ensure_session(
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
        print(f"No logs available to download from {laplist_path}.")
        return

    selected = choose_entries(entries, args.mode)
    if not selected:
        print("No entries selected.")
        return

    control_endpoint: Optional[Tuple[str, int, dict]] = None
    if not args.no_control:
        try:
            send_control_command(host, port, "pause_for_download", session=session)
            control_endpoint = (host, port, session)
            print("[sysinspect] Logging paused for download.")
        except Exception as exc:
            print(f"[warn] pause_for_download failed: {exc}")
            control_endpoint = None

    try:
        for entry in selected:
            copy_log(entry, dest_dir)
    finally:
        if control_endpoint:
            try:
                send_control_command(control_endpoint[0], control_endpoint[1], "resume_after_download", session=control_endpoint[2])
                print("[sysinspect] Logging resumed.")
            except Exception as exc:
                print(f"[warn] resume_after_download failed: {exc}")


if __name__ == "__main__":
    main()
