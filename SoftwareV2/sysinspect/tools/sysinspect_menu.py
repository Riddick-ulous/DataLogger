#!/usr/bin/env python3
from __future__ import annotations

import argparse
import atexit
import shlex
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional

REPO_ROOT = Path(__file__).resolve().parents[2]
SYSINSPECT_TOOLS = REPO_ROOT / "sysinspect" / "tools"
SYSINSPECT_ROOT = SYSINSPECT_TOOLS.parent
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
PROJECTS_DIR = REPO_ROOT / "projects"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from device_context import (  # type: ignore
    DEFAULT_KEYS_FILE,
    DEFAULT_SESSIONS_FILE,
    derive_laplist_path,
    ensure_findsys,
    get_registry_entry,
    pick_device,
)
import laplist_utils  # type: ignore
from session_state import load_foreign_slots  # type: ignore
from session_state import get_session as load_session  # type: ignore
from config_loader import load_sysadmin_config  # type: ignore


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


def run_device_control(action: str, args, extra: Optional[list[str]] = None, capture_output: bool = False, suppress_output: bool = False):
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
        if not suppress_output and result.stdout:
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


def require_live_session(args) -> bool:
    if not require_session(args):
        return False
    result = run_device_control("heartbeat", args, capture_output=True, suppress_output=True)
    if result and result.returncode != 0:
        print("[warn] connection lost. Reconnect before continuing.")
        return False
    return True


def list_laps_action(args) -> None:
    if not require_live_session(args):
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


def _resolve_laplist(args) -> Optional[Path]:
    if not args.device_alias:
        print("[warn] select a device first (Connection options -> Select device).")
        return None
    entry = get_registry_entry(args.registry, args.device_alias)
    if not entry:
        print("[warn] device not available in FindSys registry right now.")
        return None
    try:
        laplist_path = derive_laplist_path(entry)
    except SystemExit as exc:
        print(f"[warn] {exc}")
        return None
    return laplist_path


def _load_lap_entries(args) -> tuple[list[dict], Optional[Path]]:
    laplist_path = _resolve_laplist(args)
    if not laplist_path:
        return [], None
    try:
        entries = laplist_utils.load_laplist(laplist_path)
    except FileNotFoundError:
        print(f"[warn] Laplist not found at {laplist_path}")
        return [], laplist_path
    if not entries:
        print(f"[info] Laplist {laplist_path} is empty.")
    return entries, laplist_path


def _prompt_entry_selection(entries: list[dict]) -> list[dict]:
    if not entries:
        return []
    print("\nAvailable logs:")
    for idx, entry in enumerate(entries, start=1):
        print(f"{idx:>2}: {laplist_utils.format_entry(entry)}")
    print("Enter indices (e.g. '1 3 5', '2-4', or leave empty to cancel).")
    selection = input("Selection: ").strip()
    if not selection:
        return []
    chosen: list[dict] = []

    def _add_index(idx_str: str) -> None:
        try:
            idx_val = int(idx_str)
        except ValueError:
            return
        if 1 <= idx_val <= len(entries):
            chosen.append(entries[idx_val - 1])

    for part in selection.replace(",", " ").split():
        if "-" in part:
            try:
                start, end = (int(x) for x in part.split("-", 1))
            except ValueError:
                continue
            if start > end:
                start, end = end, start
            for idx_val in range(start, end + 1):
                if 1 <= idx_val <= len(entries):
                    chosen.append(entries[idx_val - 1])
        else:
            _add_index(part)
    # Deduplicate while preserving order
    seen = set()
    unique = []
    for entry in chosen:
        marker = entry.get("path")
        if marker in seen:
            continue
        seen.add(marker)
        unique.append(entry)
    return unique


def _write_temp_laplist(entries: list[dict]) -> Path:
    tmp = tempfile.NamedTemporaryFile("w", suffix=".toml", delete=False)
    tmp_path = Path(tmp.name)
    tmp.close()
    laplist_utils.save_laplist(entries, tmp_path)
    return tmp_path


def _select_logs_dir(args) -> Path:
    base = SYSINSPECT_ROOT / "logs"
    if args.device_alias:
        return base / args.device_alias
    base.mkdir(parents=True, exist_ok=True)
    device_dirs = sorted(p for p in base.iterdir() if p.is_dir())
    if not device_dirs:
        print("[info] No device-specific log directories yet. Using the global logs folder.")
        return base
    print("\nAvailable log directories:")
    for idx, path in enumerate(device_dirs, start=1):
        print(f"{idx}. {path.name} ({path})")
    choice = input("Select directory [1]: ").strip()
    try:
        idx = int(choice) - 1 if choice else 0
    except ValueError:
        idx = 0
    idx = max(0, min(idx, len(device_dirs) - 1))
    return device_dirs[idx]


def _list_log_files(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    candidates = []
    for path in directory.glob("*.dlg"):
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0
        candidates.append((mtime, path))
    candidates.sort(key=lambda item: item[0], reverse=True)
    return [path for _, path in candidates]


def _prompt_param_series(log_path: Path) -> None:
    while True:
        selection = input("View parameter series? Enter names (comma separated) or press Enter to skip: ").strip()
        if not selection:
            return
        params = [part.strip() for part in selection.replace(",", " ").split() if part.strip()]
        if not params:
            print("[warn] No parameter names detected.")
            continue
        limit_raw = input("Rows per parameter [20, 0 = all]: ").strip()
        limit_val = 20
        if limit_raw:
            try:
                limit_val = max(0, int(limit_raw))
            except ValueError:
                print("[warn] Invalid limit, please enter a number.")
                continue
        for name in params:
            cmd = [
                sys.executable,
                str(SYSINSPECT_TOOLS / "view_log.py"),
                str(log_path),
                "--param",
                name,
            ]
            if limit_val:
                cmd.extend(["--limit", str(limit_val)])
            else:
                cmd.extend(["--limit", "0"])
            run_subprocess(cmd)
        again = input("Inspect more parameters from this log? [y/N]: ").strip().lower()
        if again not in {"y", "yes"}:
            break


def download_logs_action(args) -> None:
    if not require_live_session(args):
        return
    entries, laplist_path = _load_lap_entries(args)
    if not entries:
        return
    if laplist_path:
        print(f"\nLaplist: {laplist_path}")
    else:
        print("\nLaplist: [unknown path]")
    selected = _prompt_entry_selection(entries)
    if not selected:
        print("[info] No entries selected, aborting download.")
        return
    dest = input("Destination override (leave empty for default): ").strip()
    no_control = input("Skip pause/resume? [y/N]: ").strip().lower() in {"y", "yes"}
    temp_laplist = _write_temp_laplist(selected)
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
        "--laplist",
        str(temp_laplist),
        "--mode",
        "all",
        "--no-auto-connect",
    ]
    if args.devices_dir:
        cmd.extend(["--devices-dir", str(args.devices_dir)])
    if dest:
        cmd.extend(["--dest", dest])
    if no_control:
        cmd.append("--no-control")
    try:
        run_subprocess(cmd)
    finally:
        try:
            temp_laplist.unlink()
        except FileNotFoundError:
            pass
    open_latest = input("Open latest downloaded log now? [y/N]: ").strip().lower() in {"y", "yes"}
    if open_latest:
        logs_dir = Path(dest) if dest else (SYSINSPECT_TOOLS.parent / "logs" / args.device_alias)
        cmd_view = [
            sys.executable,
            str(SYSINSPECT_TOOLS / "inspect_local.py"),
            "--logs-dir",
            str(logs_dir),
            "--auto-latest",
        ]
        run_subprocess(cmd_view)


def open_log_picker_action(args) -> None:
    logs_dir = _select_logs_dir(args)
    if not logs_dir.is_absolute():
        logs_dir = Path.cwd() / logs_dir
    logs_dir.mkdir(parents=True, exist_ok=True)
    print(f"\nLogs directory: {logs_dir}")
    log_files = _list_log_files(logs_dir)
    if log_files:
        print("Available logs (newest first):")
        for idx, path in enumerate(log_files[:20], start=1):
            try:
                stat = path.stat()
                size_kb = stat.st_size // 1024
                timestamp = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
            except OSError:
                size_kb = 0
                timestamp = "unknown"
            print(f"{idx:>2}. {path.name} ({size_kb} KB, {timestamp})")
        if len(log_files) > 20:
            print(f"... ({len(log_files) - 20} more not shown)")
    else:
        print("[info] No .dlg logs found yet; the picker will open on an empty directory.")

    selection = input("Select log # to open (Enter = launch interactive picker, q = cancel): ").strip().lower()
    if not selection:
        auto_latest = input("Jump to latest log automatically? [Y/n]: ").strip().lower()
        cmd = [
            sys.executable,
            str(SYSINSPECT_TOOLS / "inspect_local.py"),
            "--logs-dir",
            str(logs_dir),
        ]
        if not auto_latest or auto_latest in {"y", "yes", ""}:
            cmd.append("--auto-latest")
        run_subprocess(cmd)
        return
    if selection in {"q", "quit"}:
        print("[info] Picker aborted.")
        return
    try:
        idx = int(selection)
    except ValueError:
        print("[warn] Invalid selection.")
        return
    if idx < 1 or idx > len(log_files):
        print("[warn] Selection out of range.")
        return
    target = log_files[idx - 1]
    cmd = [
        sys.executable,
        str(SYSINSPECT_TOOLS / "inspect_log.py"),
        str(target),
    ]
    run_subprocess(cmd)
    _prompt_param_series(target)


def _foreign_slot_conflict(args, slot_id: int) -> Optional[dict]:
    device_key = (args.device_id or args.device_alias or "").lower()
    if not device_key:
        return None
    foreign = load_foreign_slots(args.sessions_file)
    entries = foreign.get(device_key, [])
    for entry in entries:
        try:
            current = int(entry.get("slot", -1))
        except Exception:
            continue
        if current == slot_id:
            return entry
    return None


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
                try:
                    slot_id = int(slot)
                except ValueError:
                    print("[warn] Invalid slot id.")
                    continue
                conflict = _foreign_slot_conflict(args, slot_id)
                if conflict:
                    owner = conflict.get("client_id") or conflict.get("alias") or "another client"
                    print(f"[warn] Slot {slot_id} is currently reserved by {owner}. Choose a different slot or disconnect it first.")
                    continue
                extra.extend(["--slot", str(slot_id)])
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
        print("4. Open local log picker")
        print("5. Change project")
        print("6. Exit")
        choice = input("Select option: ").strip()
        if choice == "6":
            print("Bye.")
            break
        if choice == "5":
            change_project(args)
            continue
        if choice == "4":
            open_log_picker_action(args)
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
    parser.add_argument("--registry", type=Path, help="Path to FindSys device registry")
    parser.add_argument("--devices-dir", type=Path, help="Local sandbox discovery path")
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--keys-file", type=Path, default=DEFAULT_KEYS_FILE)
    parser.add_argument("--project-name", help="Project name under 'projects/'")
    parser.add_argument("--project-root", type=Path, help="Explicit project directory")
    args = parser.parse_args()

    config = load_sysadmin_config()
    registry_value = args.registry if args.registry else Path(config["paths"]["registry"])
    args.registry = registry_value if registry_value.is_absolute() else Path.cwd() / registry_value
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
