#!/usr/bin/env python3
from __future__ import annotations

import argparse
import atexit
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
SYSINSPECT_TOOLS = REPO_ROOT / "sysinspect" / "tools"
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from device_context import DEFAULT_KEYS_FILE, DEFAULT_SESSIONS_FILE, ensure_findsys, get_registry_entry, pick_device  # type: ignore
from session_state import get_session as load_session  # type: ignore


def quote_cmd(cmd: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in cmd)


def run_subprocess(cmd: list[str]) -> None:
    print(f"\n[sysinspect] running: {quote_cmd(cmd)}\n")
    try:
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("[info] command interrupted by user")
    except subprocess.CalledProcessError as exc:
        print(f"[error] command failed with exit code {exc.returncode}")


def run_device_control(action: str, args, extra: Optional[list[str]] = None, capture_output: bool = False):
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "device_control.py"),
        action,
        "--registry",
        str(args.registry),
        "--device",
        args.device_alias,
        "--sessions-file",
        str(args.sessions_file),
        "--keys-file",
        str(args.keys_file),
    ]
    if extra:
        cmd.extend(extra)
    if capture_output:
        try:
            result = subprocess.run(cmd, capture_output=True, text=True)
        except KeyboardInterrupt:
            print("[info] command interrupted by user")
            return None
        if result.returncode != 0:
            output = result.stdout.strip() or result.stderr.strip()
            if output:
                print(output)
            return result
        if result.stdout:
            print(result.stdout.strip())
        return result
    run_subprocess(cmd)
    return None


def format_slot_usage(slots: list[dict]) -> str:
    if not slots:
        return "n/a"
    free = sum(1 for slot in slots if not slot.get("occupied"))
    total = len(slots)
    in_use = []
    for slot in slots:
        if slot.get("occupied"):
            label = slot.get("label") or f"slot{slot.get('id')}"
            client = slot.get("client_id") or "client"
            in_use.append(f"{label}->{client}")
    summary = f"{free}/{total} free"
    if in_use:
        summary += f" (in use: {', '.join(in_use)})"
    return summary


def ensure_device_selected(args, allow_skip: bool = False) -> Optional[dict]:
    alias = args.device_alias
    alias, entry = pick_device(args.registry, alias, allow_skip=allow_skip)
    if not alias or not entry:
        return None
    args.device_alias = alias
    args.device_id = entry.get("device_id") or alias
    return entry


def get_active_session(args) -> Optional[dict]:
    key = args.device_id or args.device_alias
    if not key:
        return None
    try:
        return load_session(key, args.sessions_file)
    except Exception:
        return None


def list_laps_action(args) -> None:
    clean = input("Clean missing entries? [y/N]: ").strip().lower() in {"y", "yes"}
    cmd = [
        sys.executable,
        str(SYSINSPECT_TOOLS / "list_laps.py"),
        "--device",
        args.device_alias,
        "--registry",
        str(args.registry),
        "--sessions-file",
        str(args.sessions_file),
        "--keys-file",
        str(args.keys_file),
        "--no-auto-connect",
    ]
    if args.devices_dir:
        cmd.extend(["--devices-dir", str(args.devices_dir)])
    if clean:
        cmd.append("--clean-missing")
    run_subprocess(cmd)


def download_logs_action(args) -> None:
    mode = input("Download mode [latest/all/prompt] (default latest): ").strip().lower() or "latest"
    dest = input("Destination override (leave empty for default): ").strip()
    no_control = input("Skip pause/resume? [y/N]: ").strip().lower() in {"y", "yes"}
    cmd = [
        sys.executable,
        str(SYSINSPECT_TOOLS / "download_logs.py"),
        "--device",
        args.device_alias,
        "--registry",
        str(args.registry),
        "--sessions-file",
        str(args.sessions_file),
        "--keys-file",
        str(args.keys_file),
        "--mode",
        mode,
        "--no-auto-connect",
    ]
    if args.devices_dir:
        cmd.extend(["--devices-dir", str(args.devices_dir)])
    if dest:
        cmd.extend(["--dest", dest])
    if no_control:
        cmd.append("--no-control")
    run_subprocess(cmd)


def show_menu(args, entry: Optional[dict]) -> None:
    while True:
        active_entry = get_registry_entry(args.registry, args.device_alias) if args.device_alias else None
        entry = active_entry or entry
        if entry:
            args.device_id = entry.get("device_id") or args.device_alias
        device_id = args.device_id or args.device_alias or ""
        session = get_active_session(args)
        print("\n=== SysInspector Menu ===")
        print(f"Device    : {args.device_alias or '[none]'}")
        print(f"Device ID : {device_id or '[n/a]'}")
        print(f"Registry  : {args.registry}")
        print(f"Sessions  : {args.sessions_file}")
        if session:
            print(f"Connection: slot {session['slot']} ({session.get('client_id', 'client')})")
        else:
            print("Connection: none")
        if entry:
            status = entry.get("status", "unknown")
            runtime = entry.get("log_state", "unknown")
            if entry.get("boot_mode_active"):
                runtime = "boot"
            elif entry.get("boot_mode_request"):
                runtime = "boot-request"
            print(f"Runtime   : {runtime} ({status})")
            print(f"Slots     : {format_slot_usage(entry.get('slots', []))}")
        else:
            print("Runtime   : n/a")
            print("Slots     : (device not in registry snapshot)")
        print("1. Connect / reserve slot")
        print("2. Disconnect / release slot")
        print("3. List lap entries")
        print("4. Download logs")
        print("5. Change device")
        print("6. Exit")

        choice = input("Select option: ").strip()
        if choice == "6":
            print("Bye.")
            break
        if choice == "5":
            entry = ensure_device_selected(args)
            if not entry:
                print("[warn] Device selection aborted.")
                continue
            device_id = entry.get("device_id") or args.device_alias
            continue
        if choice == "1":
            entry = entry or ensure_device_selected(args)
            if not entry:
                print("[warn] Select a device first.")
                continue
            device_id = entry.get("device_id") or args.device_alias
            slot = input("Slot ID override [auto]: ").strip()
            client = input("Client ID override [leave empty for stored value]: ").strip()
            extra = []
            if slot:
                extra.extend(["--slot", slot])
            if client:
                extra.extend(["--client-id", client])
            run_device_control("connect", args, extra=extra)
            continue
        if choice == "2":
            if not session:
                print("[warn] No active session stored.")
                continue
            run_device_control("disconnect", args)
            continue
        if choice == "3":
            entry = entry or ensure_device_selected(args)
            if not entry:
                print("[warn] Select a device first.")
                continue
            if not session:
                print("[warn] Connect to the device first.")
                continue
            list_laps_action(args)
            continue
        if choice == "4":
            entry = entry or ensure_device_selected(args)
            if not entry:
                print("[warn] Select a device first.")
                continue
            if not session:
                print("[warn] Connect to the device first.")
                continue
            download_logs_action(args)
            continue
        print("Unknown option, try again.")


def main() -> None:
    parser = argparse.ArgumentParser(description="SysInspector helper menu")
    parser.add_argument("--device", help="Device alias from FindSys (omit to select interactively)")
    parser.add_argument("--registry", type=Path, default=Path("sysadmin/state/findsys_devices.toml"))
    parser.add_argument("--devices-dir", type=Path, help="Local sandbox discovery path")
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--keys-file", type=Path, default=DEFAULT_KEYS_FILE)
    args = parser.parse_args()

    args.registry = args.registry if args.registry.is_absolute() else Path.cwd() / args.registry
    if args.devices_dir and not args.devices_dir.is_absolute():
        args.devices_dir = Path.cwd() / args.devices_dir
    if not args.sessions_file.is_absolute():
        args.sessions_file = Path.cwd() / args.sessions_file
    if not args.keys_file.is_absolute():
        args.keys_file = Path.cwd() / args.keys_file
    args.device_alias = args.device
    args.device_id = None

    ensure_findsys(args.registry, args.devices_dir)
    entry = ensure_device_selected(args, allow_skip=True)

    def _auto_disconnect() -> None:
        session = get_active_session(args)
        if session and args.device_alias:
            run_device_control("disconnect", args, capture_output=True)

    atexit.register(_auto_disconnect)
    show_menu(args, entry)


if __name__ == "__main__":
    main()
