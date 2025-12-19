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
PROJECTS_DIR = REPO_ROOT / "projects"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from device_context import (  # type: ignore
    DEFAULT_KEYS_FILE,
    DEFAULT_SESSIONS_FILE,
    ensure_findsys,
    get_registry_entry,
    pick_device,
)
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
    if not args.device_alias:
        print("[warn] select a device first (Connection options -> Select device).")
        return None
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


def list_projects() -> list[Path]:
    if not PROJECTS_DIR.exists():
        return []
    return sorted(p for p in PROJECTS_DIR.iterdir() if p.is_dir())


def choose_project() -> tuple[Optional[str], Optional[Path]]:
    projects = list_projects()
    if not projects:
        print(f"[warn] no projects found under {PROJECTS_DIR}")
        return None, None
    print("\nAvailable projects:")
    for idx, project in enumerate(projects, 1):
        print(f"{idx}. {project.name} ({project})")
    choice = input("Select project [1]: ").strip()
    idx = int(choice) - 1 if choice else 0
    idx = max(0, min(idx, len(projects) - 1))
    selected = projects[idx]
    return selected.name, selected


def change_project(args) -> None:
    name, path = choose_project()
    if not name or not path:
        print("[warn] project selection aborted.")
        return
    args.project_name = name
    args.project_root = path
    print(f"[sysinspect] project set to {name} ({path})")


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


def ensure_device_selected(args, *, allow_skip: bool = False) -> Optional[dict]:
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


def require_device(args) -> bool:
    if not args.device_alias:
        print("[warn] select a device via Connection options first.")
        return False
    return True


def require_session(args) -> bool:
    if not require_device(args):
        return False
    if not get_active_session(args):
        print("[warn] connect to the device first (Connection options -> Connect).")
        return False
    return True


def list_laps_action(args) -> None:
    if not require_session(args):
        return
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
    if not require_session(args):
        return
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


def connection_menu(args) -> None:
    while True:
        session = get_active_session(args)
        entry = get_registry_entry(args.registry, args.device_alias) if args.device_alias else None
        print("\n--- Connection ---")
        print(f"Device : {args.device_alias or '[none]'}")
        if entry:
            print(f"Runtime: {entry.get('log_state', 'unknown')} ({entry.get('status', 'unknown')})")
            print(f"Slots  : {format_slot_usage(entry.get('slots', []))}")
        else:
            print("Runtime: n/a")
            print("Slots  : (device not in registry snapshot)")
        if session:
            print(f"[info] Active session: slot {session['slot']} ({session.get('client_id', 'client')})")
        else:
            print("[info] Active session: none")
        print("1. Select device")
        print("2. Show status")
        print("3. Connect / reserve slot")
        print("4. Disconnect / release slot")
        print("5. Back")
        choice = input("Select connection option: ").strip()
        if choice == "5":
            break
        if choice == "1":
            entry = ensure_device_selected(args)
            if not entry:
                print("[warn] device selection aborted.")
            continue
        if choice == "2":
            if not require_device(args):
                continue
            run_device_control("status", args, capture_output=True)
            continue
        if choice == "3":
            if not require_device(args):
                continue
            slot = input("Slot ID override [auto]: ").strip()
            client = input("Client ID override [leave empty for stored value]: ").strip()
            extra: list[str] = []
            if slot:
                extra.extend(["--slot", slot])
            if client:
                extra.extend(["--client-id", client])
            run_device_control("connect", args, extra=extra)
            continue
        if choice == "4":
            if not require_session(args):
                continue
            run_device_control("disconnect", args)
            continue
        print("Unknown option, try again.")


def show_menu(args) -> None:
    while True:
        entry = get_registry_entry(args.registry, args.device_alias) if args.device_alias else None
        if entry:
            args.device_id = entry.get("device_id") or args.device_alias
        session = get_active_session(args)
        print("\n=== SysInspector Menu ===")
        print(f"Project   : {args.project_name or '[none]'}")
        print(f"Device    : {args.device_alias or '[none]'}")
        print(f"Device ID : {args.device_id or '[n/a]'}")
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
        print("1. Connection options")
        print("2. List lap entries")
        print("3. Download logs")
        print("4. Change project")
        print("5. Exit")
        choice = input("Select option: ").strip()
        if choice == "5":
            print("Bye.")
            break
        if choice == "4":
            change_project(args)
            continue
        if choice == "3":
            download_logs_action(args)
            continue
        if choice == "2":
            list_laps_action(args)
            continue
        if choice == "1":
            connection_menu(args)
            continue
        print("Unknown option, try again.")


def main() -> None:
    parser = argparse.ArgumentParser(description="SysInspector helper menu")
    parser.add_argument("--device", help="Device alias from FindSys (omit to select interactively)")
    parser.add_argument("--registry", type=Path, default=Path("sysadmin/state/findsys_devices.toml"))
    parser.add_argument("--devices-dir", type=Path, help="Local sandbox discovery path")
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--keys-file", type=Path, default=DEFAULT_KEYS_FILE)
    parser.add_argument("--project-name", help="Project name under 'projects/'")
    parser.add_argument("--project-root", type=Path, help="Explicit project directory")
    args = parser.parse_args()

    args.registry = args.registry if args.registry.is_absolute() else Path.cwd() / args.registry
    if args.devices_dir and not args.devices_dir.is_absolute():
        args.devices_dir = Path.cwd() / args.devices_dir
    if not args.sessions_file.is_absolute():
        args.sessions_file = Path.cwd() / args.sessions_file
    if not args.keys_file.is_absolute():
        args.keys_file = Path.cwd() / args.keys_file
    if args.project_root and not args.project_root.is_absolute():
        args.project_root = Path.cwd() / args.project_root
    if args.project_root and not args.project_name:
        args.project_name = args.project_root.name
    elif args.project_name and not args.project_root:
        candidate = PROJECTS_DIR / args.project_name
        if candidate.exists():
            args.project_root = candidate
    args.device_alias = args.device
    args.device_id = None

    ensure_findsys(args.registry, args.devices_dir, sessions_path=args.sessions_file)

    def _auto_disconnect() -> None:
        session = get_active_session(args)
        if session and args.device_alias:
            run_device_control("disconnect", args, capture_output=True)

    atexit.register(_auto_disconnect)

    show_menu(args)


if __name__ == "__main__":
    main()
