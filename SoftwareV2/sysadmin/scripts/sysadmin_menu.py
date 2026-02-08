#!/usr/bin/env python3
from __future__ import annotations

import argparse
import atexit
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
PROJECTS_DIR = REPO_ROOT / "projects"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from config_loader import load_project_config, load_sysadmin_config, get_default_project_info, get_default_layout_info
DEFAULT_PROJECT_NAME, DEFAULT_PROJECT_ROOT = get_default_project_info()
DEFAULT_REGISTRY = REPO_ROOT / "sysadmin" / "state" / "findsys_devices.toml"
STATE_DIR = REPO_ROOT / "sysadmin" / "state"

from session_state import (
    DEFAULT_KEYS_FILE,
    DEFAULT_SESSIONS_FILE,
    get_session as load_session,
    clear_session,
    touch_session,
    decrement_session,
    load_foreign_slots,
)  # type: ignore
from findsys_helpers import (  # type: ignore
    load_registry_entries,
    prompt_for_device,
    start_findsys_monitor,
    start_session_watchdog,
)
from sysadmin.live.layout_runtime import LayoutManager  # type: ignore
from sysadmin.debug_log import log_event, capture_registry_entry, capture_connections_state  # type: ignore

SESSIONS_FILE = DEFAULT_SESSIONS_FILE if DEFAULT_SESSIONS_FILE.is_absolute() else REPO_ROOT / DEFAULT_SESSIONS_FILE
KEYS_FILE = DEFAULT_KEYS_FILE if DEFAULT_KEYS_FILE.is_absolute() else REPO_ROOT / DEFAULT_KEYS_FILE

try:
    from deploy_project import run_build as run_build_pipeline  # type: ignore
except Exception:  # pragma: no cover - optional import
    run_build_pipeline = None


def _ensure_layout_manager(args) -> LayoutManager:
    manager = getattr(args, "layout_manager", None)
    if manager is None:
        layout_id, page_id = get_default_layout_info()
        manager = LayoutManager(layout_id=layout_id, default_page=page_id)
        args.layout_manager = manager
        args.layout_page = manager.current_page_id
    return manager


def _dynamic_table_path(page_id: str) -> Path:
    safe = page_id.replace("/", "_")
    return STATE_DIR / f"dynamic_table_{safe}.toml"


def regenerate_dynamic_table(args, page_id: Optional[str] = None, announce: bool = True) -> Optional[Path]:
    manager = _ensure_layout_manager(args)
    if page_id:
        try:
            manager.set_current_page(page_id)
        except ValueError as exc:
            print(f"[warn] {exc}")
            return None
        args.layout_page = manager.current_page_id
    if not manager.current_page_id:
        print("[warn] Layout has no active page configured.")
        return None
    target = _dynamic_table_path(manager.current_page_id)
    artifact = manager.build_dynamic_table()
    artifact.write(target)
    args.dynamic_table_path = target
    if announce:
        print(f"[live] dynamic table for page '{manager.current_page_id}' written to {target}")
    _push_live_layout(args, manager, target)
    return target


def _push_live_layout(args, manager: LayoutManager, table_path: Path) -> None:
    if not getattr(args, "live_enabled", False):
        return
    device_key = args.device_id or args.device_alias
    if not device_key or not table_path.exists():
        return
    session = get_active_session(device_key)
    if not session:
        return
    extra = ["--dynamic-table", str(table_path)]
    if manager.layout.layout_id:
        extra.extend(["--layout-id", manager.layout.layout_id])
    if manager.current_page_id:
        extra.extend(["--page-id", manager.current_page_id])
    result = run_device_control("update_live_layout", args, extra=extra, capture_output=True)
    if result and result.returncode == 0:
        output = (result.stdout or "").strip()
        if output:
            try:
                payload = json.loads(output)
                count = payload.get("entries_count")
                desc = f"{count} entries" if count is not None else "ok"
                print(f"[live] pushed dynamic table ({desc})")
                log_event(
                    "live_layout_pushed",
                    device=args.device_alias,
                    device_id=args.device_id,
                    layout_id=manager.layout.layout_id if manager else None,
                    page_id=manager.current_page_id,
                    entries=count,
                    table=str(table_path),
                )
            except json.JSONDecodeError:
                print(output)


def launch_live_gui(args, manager: LayoutManager, page_id: Optional[str] = None, *, table_path: Optional[Path] = None, reason: str = "manual") -> bool:
    if not getattr(args, "live_enabled", False):
        print("[warn] Live streaming is disabled; GUI launch skipped.")
        return False
    session = get_active_session(args.device_id or args.device_alias)
    if not session:
        print("[warn] no active session. Connect first.")
        return False
    page_id = page_id or manager.current_page_id or manager.layout.default_page
    if not page_id:
        print("[warn] layout has no page to preview.")
        return False
    registry_entry = getattr(args, "_registry_entry", None)
    host = args.host
    live_port = getattr(args, "live_port", None)
    if registry_entry:
        host = registry_entry.get("ip") or registry_entry.get("host_ip") or host
        live_port = registry_entry.get("live_port", live_port)
    if not host:
        print("[warn] host unknown. Discovery entry missing IP.")
        return False
    live_port_value = live_port or getattr(args, "live_port", None)
    if not live_port_value:
        print("[warn] live-port unknown. Update discovery info or set --live-port.")
        return False
    cmd = [
        sys.executable,
        str(REPO_ROOT / "sysadmin" / "live" / "live_gui.py"),
        "--layout-id",
        manager.layout.layout_id,
        "--page",
        page_id,
        "--device",
        args.device_alias,
        "--registry",
        str(args.registry),
        "--sessions-file",
        str(SESSIONS_FILE),
        "--slot",
        str(session.get("slot")),
        "--host",
        host,
        "--live-port",
        str(live_port_value),
        "--control-port",
        str(args.port),
    ]
    if table_path and table_path.exists():
        cmd.extend(["--dynamic-table", str(table_path)])
    device_root_ctx = getattr(args, "_device_root_current", None)
    if device_root_ctx:
        cmd.extend(["--device-root", str(device_root_ctx)])
    launch_detached(cmd, "live_gui preview")
    args._live_gui_started = True
    log_event(
        "live_gui_launch",
        device=args.device_alias,
        host=host,
        live_port=live_port_value,
        slot=session.get("slot"),
        layout_id=manager.layout.layout_id,
        page_id=page_id,
        dynamic_table=str(table_path) if table_path else None,
        reason=reason,
    )
    return True


def quote_cmd(cmd: list[str]) -> str:
    return " ".join(shlex.quote(part) for part in cmd)


def run_command(cmd: list[str]) -> None:
    print(f"\n[sysadmin] running: {quote_cmd(cmd)}\n")
    try:
        subprocess.run(cmd, check=True)
    except KeyboardInterrupt:
        print("[info] command interrupted by user")
    except subprocess.CalledProcessError as exc:
        print(f"[error] command failed with exit code {exc.returncode}")


def run_device_control(action: str, args, extra: list[str] | None = None, capture_output: bool = False):
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "device_control.py"),
        action,
        "--registry",
        str(args.registry),
    ]
    if args.device_alias:
        cmd.extend(["--device", args.device_alias])
    else:
        cmd.extend(["--host", args.host, "--port", str(args.port)])
    cmd.extend(["--sessions-file", str(SESSIONS_FILE)])
    cmd.extend(["--keys-file", str(KEYS_FILE)])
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
        return result
    run_command(cmd)
    return None


def get_active_session(device_key: Optional[str]) -> Optional[dict]:
    if not device_key:
        return None
    try:
        return load_session(device_key, SESSIONS_FILE)
    except Exception:
        return None


def _mask_token(token: Optional[str]) -> Optional[str]:
    if not token:
        return None
    if len(token) <= 6:
        return token
    return f"{token[:4]}…{token[-2:]}"


def _log_snapshot(args, entry: Optional[dict], session: Optional[dict], *, event: str = "sysadmin_snapshot", extra: Optional[dict] = None) -> None:
    manager = getattr(args, "layout_manager", None)
    payload = {
        "device_alias": args.device_alias,
        "device_id": getattr(args, "device_id", None),
        "project": getattr(args, "project_name", None),
        "host": getattr(args, "host", None),
        "port": getattr(args, "port", None),
        "live_port": getattr(args, "live_port", None),
        "layout_id": manager.layout.layout_id if manager else None,
        "layout_page": getattr(args, "layout_page", None),
        "dynamic_table": str(getattr(args, "dynamic_table_path", "")) if getattr(args, "dynamic_table_path", None) else None,
    }
    if session:
        payload.update(
            {
                "session_slot": session.get("slot"),
                "session_client": session.get("client_id"),
                "session_token": _mask_token(session.get("session_token")),
            }
        )
    if entry:
        payload.update(
            {
                "device_status": entry.get("status"),
                "runtime": entry.get("log_state"),
                "boot_active": bool(entry.get("boot_mode_active")),
                "boot_request": bool(entry.get("boot_mode_request")),
                "slots": entry.get("slots"),
                "live_port_device": entry.get("live_port"),
                "receiver_status": entry.get("receiver_status"),
                "last_seen": entry.get("last_seen"),
            }
        )
    registry_snapshot = capture_registry_entry(getattr(args, "registry", None), args.device_alias)
    if registry_snapshot:
        payload["registry_snapshot"] = registry_snapshot
    device_root_ref = getattr(args, "_device_root_current", None)
    connections_snapshot = capture_connections_state(device_root_ref)
    if connections_snapshot:
        payload["connections_snapshot"] = connections_snapshot
    if extra:
        payload.update(extra)
    # remove None values to keep log compact
    payload = {k: v for k, v in payload.items() if v not in (None, "")}
    log_event(event, **payload)


def find_registry_entry(registry_path: Path, alias: Optional[str]) -> Optional[dict]:
    if not alias:
        return None
    alias_lower = alias.lower()
    for entry in load_registry_entries(registry_path):
        entry_alias = (entry.get("alias") or "").lower()
        entry_id = (entry.get("device_id") or "").lower()
        if alias_lower in (entry_alias, entry_id):
            return entry
    return None


def require_device(args) -> bool:
    if not args.device_alias:
        print("[warn] select a device first (Connection / power options -> Select device).")
        return False
    return True


def require_session(args) -> bool:
    if not require_device(args):
        return False
    session = get_active_session(args.device_id or args.device_alias)
    if not session:
        print("[warn] no active session. Connect via Connection / power options -> Connect.")
        return False
    return True


def _maybe_update_device_root(args, device_root: Path, entry: Optional[dict]) -> Path:
    if not entry:
        return device_root
    new_root = entry.get("device_root")
    if new_root and not getattr(args, "device_root_locked", False):
        path = Path(new_root)
        print(f"[sysadmin] device root switched to {path}")
        return path
    if not new_root:
        print("[info] Selected device did not expose a device_root path; keeping current sandbox.")
    return device_root


def ensure_device_alias(args, device_root: Path) -> Path:
    if not args.device_alias:
        args.device_id = None
        return device_root
    entry = find_registry_entry(args.registry, args.device_alias)
    if not entry:
        print(f"[warn] Device '{args.device_alias}' not found in registry {args.registry}")
        args.device_id = None
        return device_root
    args.device_id = entry.get("device_id") or args.device_alias
    return _maybe_update_device_root(args, device_root, entry)


def require_device(args) -> bool:
    if not args.device_alias:
        print("[warn] select a device first (option 13).")
        return False
    return True


def require_project(project_root: Optional[Path], label: str = "this action") -> bool:
    if not project_root:
        print(f"[warn] {label} requires a project. Use option 12 to select one.")
        return False
    return True


def _format_slot_usage(slots: list[dict]) -> str:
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
    summary = f"{free}/{total} free"
    if in_use:
        summary += f" (in use: {', '.join(in_use)})"
    return summary


def _print_status_summary(payload: dict) -> None:
    state = payload.get("state", {})
    log_state = state.get("log_state", "unknown")
    boot_active = state.get("boot_mode_active", False)
    boot_request = state.get("boot_mode_request", False)
    logging_flag = state.get("logging_enabled", False)
    print(
        f"Log state: {log_state} | logging={logging_flag} | boot_active={boot_active} | boot_request={boot_request}"
    )
    last_log = state.get("last_logfile", "")
    if last_log:
        print(f"Last logfile: {last_log}")
    slots = payload.get("slots", [])
    if slots:
        print(f"Slots: {_format_slot_usage(slots)}")


def _slot_conflict(device_id: Optional[str], slot_id: Optional[int]) -> Optional[dict]:
    if not device_id or slot_id is None:
        return None
    foreign = load_foreign_slots(SESSIONS_FILE)
    entries = foreign.get(device_id.lower(), [])
    for entry in entries:
        try:
            current = int(entry.get("slot", -1))
        except Exception:
            continue
        if current == slot_id:
            return entry
    return None


def launch_detached(cmd: list[str], label: str) -> None:
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        proc = subprocess.Popen(cmd, creationflags=creationflags)
        print(f"[sysadmin] started {label} in a new console window (PID {proc.pid})")
    else:
        proc = subprocess.Popen(cmd)
        print(f"[sysadmin] started {label} (PID {proc.pid}); output is attached to this session.")


def ensure_exists(path: Path) -> bool:
    if path.exists():
        return True
    print(f"[warn] {path} does not exist ? run the relevant build step first.")
    return False


def sync_project_runtime(project_runtime: Path, device_root: Path) -> None:
    if not ensure_exists(project_runtime):
        return
    target = device_root / "runtime"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(project_runtime, target)
    print(f"[sysadmin] copied project runtime -> {target}")


def sync_project_bootloader(project_runtime: Path, device_root: Path) -> None:
    if not ensure_exists(project_runtime):
        return
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "sync_bootloader.py"),
        "--device-root",
        str(device_root),
        "--source-runtime",
        str(project_runtime),
    ]
    run_command(cmd)


def deploy_project(device_root: Path, project: str, project_root: Optional[Path] = None) -> None:
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "deploy_project.py"),
        "--project",
        project,
        "--device-root",
        str(device_root),
    ]
    if project_root is not None:
        cmd.extend(["--project-root", str(project_root)])
    run_command(cmd)


def start_power_on(device_root: Path, host: str, port: int, live_port: int, discovery_addr: str, discovery_port: int, discovery_interval: float, runtime_root: Path, live_enabled: bool) -> None:
    power_on = runtime_root / "power_on.py"
    if not ensure_exists(power_on):
        return
    cmd = [
        sys.executable,
        str(power_on),
        "--device-root",
        str(device_root),
        "--host",
        host,
        "--port",
        str(port),
        "--live-port",
        str(live_port),
        "--discovery-address",
        discovery_addr,
        "--discovery-port",
        str(discovery_port),
        "--discovery-interval",
        str(discovery_interval),
    ]
    if live_enabled:
        cmd.append("--live-enabled")
    else:
        cmd.append("--no-live")
    launch_detached(cmd, "power_on.py")


def push_file_via_network(
    device_alias: str,
    registry: Path,
    *,
    source: Path | None = None,
    zip_dir: Path | None = None,
    remote_name: str,
    target: str,
) -> None:
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "push_via_network.py"),
        "--device",
        device_alias,
        "--registry",
        str(registry),
        "--target",
        target,
        "--remote-name",
        remote_name,
    ]
    if source is not None:
        cmd.extend(["--file", str(source)])
    elif zip_dir is not None:
        cmd.extend(["--zip-dir", str(zip_dir)])
    else:
        print("[error] push requires either a file or a directory.")
        return
    run_command(cmd)


def run_simulator(device_root: Path, runtime_root: Path) -> None:
    simulator = runtime_root / "simulate_logging.py"
    if not ensure_exists(simulator):
        return
    cmd = [
        sys.executable,
        str(simulator),
        "--device-root",
        str(device_root),
    ]
    run_command(cmd)


def create_project_workspace(include_user_modules: bool) -> None:
    project_name = input("New project name: ").strip()
    if not project_name:
        print("[warn] project name required")
        return
    description = input("Description [Clone]: ").strip() or "Clone"
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "new_project.py"),
        project_name,
        "--description",
        description,
        "--use-default-configs",
    ]
    if include_user_modules:
        cmd.append("--include-user-modules")
    run_command(cmd)


def select_project() -> tuple[Optional[str], Optional[Path]]:
    projects = [p for p in PROJECTS_DIR.iterdir() if p.is_dir() and (p / "firmware" / "runtime").exists()]
    projects.sort()
    if not projects:
        print(f"[warn] no projects found in {PROJECTS_DIR}")
        return None, None
    print("Available projects:")
    for idx, proj in enumerate(projects, 1):
        print(f"{idx}. {proj.name}")
    choice = input("Select project [1]: ").strip()
    idx = int(choice) - 1 if choice else 0
    idx = max(0, min(idx, len(projects) - 1))
    return projects[idx].name, projects[idx]


def build_project_artifacts() -> None:
    if run_build_pipeline is None:
        print("[warn] build pipeline unavailable (deploy_project import failed)")
        return
    try:
        run_build_pipeline()
    except Exception as exc:  # pragma: no cover - build errors bubble
        print(f"[error] build pipeline failed: {exc}")


def debug_menu(device_root: Path, project_runtime: Path, args) -> None:
    project_root = project_runtime.parent.parent
    while True:
        actions = {
            "1": ("Deploy project (build + copy artefacts)", lambda: deploy_project(device_root, args.project_name, project_root)),
            "2": ("Sync runtime from project into device", lambda: sync_project_runtime(project_runtime, device_root)),
            "3": ("Sync bootloader/receiver/discovery into device", lambda: sync_project_bootloader(project_runtime, device_root)),
        }
        print("\n--- Debug: Direct File Copy ---")
        for key in sorted(actions):
            print(f"{key}. {actions[key][0]}")
        print("4. Back")
        choice = input("Select debug option: ").strip()
        if choice == "4":
            break
        action = actions.get(choice)
        if not action:
            print("Unknown option, try again.")
            continue
        action[1]()


def connection_menu(device_root: Path, args) -> Path:
    updated_root = device_root
    while True:
        args._device_root_current = device_root
        entry = find_registry_entry(args.registry, args.device_alias) if args.device_alias else None
        session, entry = sync_session_state(args, entry)
        print("\n--- Connection / Power ---")
        print(f"Device : {args.device_alias or '[none]'}")
        if entry:
            status = entry.get("status", "unknown")
            runtime = entry.get("log_state", "unknown")
            if entry.get("boot_mode_active"):
                runtime = "boot"
            elif entry.get("boot_mode_request"):
                runtime = "boot-request"
            print(f"Runtime: {runtime} ({status})")
            print(f"Slots  : {_format_slot_usage(entry.get('slots', []))}")
        else:
            print("Runtime: n/a")
            print("Slots  : (device not in registry snapshot)")
        if session:
            print(f"[info] Active session: slot {session['slot']} ({session.get('client_id', 'client')})")
        else:
            print("[info] Active session: none")
        print("1. Select device")
        print("2. Show status")
        print("3. Connect (reserve slot)")
        print("4. Disconnect (release slot)")
        print("5. Power off device")
        print("6. Reboot device")
        print("7. Back")
        choice = input("Select connection option: ").strip()
        if choice == "7":
            break
        if choice == "1":
            alias, entry = prompt_for_device(args.registry, allow_skip=True)
            if not alias or not entry:
                print("[warn] Device selection aborted.")
                continue
            args.device_alias = alias
            args.device_id = entry.get("device_id") or alias
            updated_root = _maybe_update_device_root(args, updated_root, entry)
            continue
        if choice == "2":
            if not args.device_alias:
                print("[warn] Select a device first.")
                continue
            result = run_device_control("status", args, capture_output=True)
            if result and result.returncode == 0 and result.stdout:
                try:
                    payload = json.loads(result.stdout)
                    _print_status_summary(payload)
                except json.JSONDecodeError:
                    print(result.stdout.strip())
            continue
        if choice == "3":
            if not args.device_alias:
                print("[warn] Select a device first.")
                continue
            extra: list[str] = []
            slot = input("Slot ID [auto]: ").strip()
            if slot:
                try:
                    slot_id = int(slot)
                except ValueError:
                    print("[warn] Invalid slot id.")
                    continue
                conflict = _slot_conflict(args.device_id or args.device_alias, slot_id)
                if conflict:
                    owner = conflict.get("client_id") or conflict.get("alias") or "another client"
                    print(f"[warn] Slot {slot_id} is currently reserved by {owner}. Disconnect it first or pick another slot.")
                    continue
                extra.extend(["--slot", str(slot_id)])
            result = run_device_control("connect", args, extra=extra, capture_output=True)
            if result and result.returncode == 0:
                session = get_active_session(args.device_id or args.device_alias)
                if session:
                    print(
                        f"[sysadmin] Connection established on slot {session['slot']} ({session.get('client_id', 'client')})"
                    )
                    if getattr(args, "live_enabled", False):
                        table_path = regenerate_dynamic_table(args)
                        if getattr(args, "auto_live_gui", False):
                            manager = _ensure_layout_manager(args)
                            launch_live_gui(
                                args,
                                manager,
                                manager.current_page_id,
                                table_path=table_path,
                                reason="auto_connect",
                            )
                    else:
                        print("[info] Live streaming is disabled; skipping dynamic-table push.")
                    entry_snapshot = find_registry_entry(args.registry, args.device_alias)
                    _log_snapshot(args, entry_snapshot, session, event="session_connected")
            continue
        if choice == "4":
            if not session:
                print("[warn] No active session stored. Nothing to disconnect.")
                continue
            result = run_device_control("disconnect", args, capture_output=True)
            if result and result.returncode == 0:
                print("[sysadmin] Session released.")
                entry_snapshot = find_registry_entry(args.registry, args.device_alias) if args.device_alias else entry
                _log_snapshot(args, entry_snapshot, None, event="session_disconnected")
            continue
        if choice == "5":
            if not args.device_alias:
                print("[warn] Select a device first.")
                continue
            result = run_device_control("power_off", args, capture_output=True)
            if result and result.returncode == 0:
                print("[sysadmin] Power-off request sent.")
            continue
        if choice == "6":
            if not args.device_alias:
                print("[warn] Select a device first.")
                continue
            result = run_device_control("reboot", args, capture_output=True)
            if result and result.returncode == 0:
                print("[sysadmin] Reboot request sent.")
            continue
        print("Unknown option, try again.")
    return updated_root


def live_layout_menu(args) -> None:
    manager = _ensure_layout_manager(args)
    while True:
        current_page = manager.current_page_id or "[none]"
        print("\n--- Live Layout ---")
        print(f"Active page : {current_page}")
        print(f"Layout ID   : {manager.layout.layout_id}")
        print(f"Live stream : {'enabled' if getattr(args, 'live_enabled', False) else 'disabled'}")
        if getattr(args, "dynamic_table_path", None):
            print(f"Dynamic tbl : {args.dynamic_table_path}")
        pages = manager.list_pages()
        print("Pages:", ", ".join(pages))
        print("1. Select page")
        print("2. Regenerate dynamic table")
        print("3. Show page description")
        print("4. Launch GUI preview (PySide6)")
        print("5. Back")
        choice = input("Select live-layout option: ").strip()
        if choice == "5":
            break
        if choice == "3":
            print()
            print(manager.describe_page())
            continue
        if choice == "2":
            if not getattr(args, "live_enabled", False):
                print("[info] Live streaming is disabled. Use --enable-live to push layouts.")
                continue
            regenerate_dynamic_table(args)
            continue
        if choice == "1":
            if not pages:
                print("[warn] layout has no pages defined.")
                continue
            for idx, page_id in enumerate(pages, 1):
                marker = " (active)" if page_id == current_page else ""
                print(f"{idx}. {page_id}{marker}")
            selection = input("Select page [number]: ").strip()
            try:
                idx = int(selection) - 1 if selection else 0
            except ValueError:
                print("[warn] invalid selection.")
                continue
            if idx < 0 or idx >= len(pages):
                print("[warn] selection out of range.")
                continue
            manager.set_current_page(pages[idx])
            args.layout_page = manager.current_page_id
            regenerate_dynamic_table(args)
            continue
        if choice == "4":
            if not getattr(args, "live_enabled", False):
                print("[warn] Live streaming is disabled. Start SysAdmin with --enable-live to preview the GUI.")
                continue
            if not require_session(args):
                continue
            page_id = manager.current_page_id or manager.layout.default_page
            if not page_id:
                print("[warn] layout has no page to preview.")
                continue
            table_path = regenerate_dynamic_table(args, announce=False)
            if table_path is None:
                print("[warn] dynamic table could not be generated for the selected page.")
                continue
            launch_live_gui(
                args,
                manager,
                page_id,
                table_path=getattr(args, "dynamic_table_path", None),
                reason="manual",
            )
            continue
        print("Unknown option, try again.")


def runtime_control_menu(args) -> None:
    actions = {
        "1": ("Start logging", lambda: require_session(args) and run_device_control("start_logging", args)),
        "2": ("Stop logging", lambda: require_session(args) and run_device_control("stop_logging", args)),
        "3": ("Show status", lambda: require_device(args) and run_device_control("status", args)),
        "4": ("Clear logs / laplist", lambda: require_session(args) and run_device_control("clear_logs", args)),
        "5": ("Enter boot mode (set flag, requires reboot)", lambda: require_session(args) and run_device_control("enter_boot_mode", args)),
        "6": ("Start runtime (exit boot mode)", lambda: require_session(args) and run_device_control("start_runtime", args)),
    }
    while True:
        print("\n--- Runtime Control ---")
        for key in sorted(actions):
            print(f"{key}. {actions[key][0]}")
        print("7. Back")
        choice = input("Select runtime-control option: ").strip()
        if choice == "7":
            break
        action = actions.get(choice)
        if not action:
            print("Unknown option, try again.")
            continue
        action[1]()


def show_menu(device_root: Path, project_root: Optional[Path], args) -> None:
    while True:
        project_runtime = None
        config_path = None
        log_path = None
        if project_root:
            project_runtime = project_root / "firmware" / "runtime"
            config_path = args.config_path or (project_root / "artefacts" / "configs" / "default.toml")
            log_path = args.log_layout_path or (project_root / "artefacts" / "log_layouts" / "default.toml")

        registry_entry = find_registry_entry(args.registry, args.device_alias)
        session, registry_entry = sync_session_state(args, registry_entry)  # type: ignore[name-defined]
        _log_snapshot(args, registry_entry, session, event="sysadmin_status")

        args._registry_entry = registry_entry
        args._active_session = session

        actions = {
            "1": ("Build artefacts (no copy)", lambda: require_project(project_root, "Building artefacts") and build_project_artifacts()),
            "2": (
                "Start device power_on (receiver + discovery)",
                lambda: require_project(project_root, "Power on")
                and start_power_on(
                    device_root,
                    args.host,
                    args.port,
                    args.live_port,
                    args.discovery_address,
                    args.discovery_port,
                    args.discovery_interval,
                    project_runtime,
                    args.live_enabled,
                ),
            ),
            "3": (
                "Start FindSys monitor",
                lambda: start_findsys_monitor(args.registry, args.devices_dir if args.devices_dir else None, force=True),
            ),
            "4": (
                "Push config via network",
                lambda: require_device(args)
                and require_project(project_root, "Pushing config")
                and ensure_exists(config_path)
                and push_file_via_network(
                    args.device_alias,
                    args.registry,
                    source=config_path,
                    remote_name=config_path.name,
                    target="artefact",
                ),
            ),
            "5": (
                "Push log layout via network",
                lambda: require_device(args)
                and require_project(project_root, "Pushing log layout")
                and ensure_exists(log_path)
                and push_file_via_network(
                    args.device_alias,
                    args.registry,
                    source=log_path,
                    remote_name=log_path.name,
                    target="artefact",
                ),
            ),
            "6": (
                "Push runtime via network (zip project runtime)",
                lambda: require_device(args)
                and require_project(project_root, "Pushing runtime")
                and ensure_exists(project_runtime)
                and push_file_via_network(
                    args.device_alias,
                    args.registry,
                    zip_dir=project_runtime,
                    remote_name="runtime_package.zip",
                    target="runtime",
                ),
            ),
            "7": (
                "Run firmware simulator (simulate_logging)",
                lambda: require_project(project_root, "Running simulator") and run_simulator(device_root, project_runtime),
            ),
            "8": (
                "Create new project workspace",
                lambda: create_project_workspace(args.include_user_modules),
            ),
            "9": (
                "Debug options (direct file copy)",
                lambda: require_project(project_root, "Debug file copy") and debug_menu(device_root, project_runtime, args),
            ),
            "10": ("Connection / power options", lambda: connection_menu(device_root, args)),
            "11": ("Runtime control (logging/boot)", lambda: require_device(args) and runtime_control_menu(args)),
            "12": ("Live layout (dynamic table)", lambda: live_layout_menu(args)),
        }

        print("\n=== SysAdmin Menu ===")
        print(f"Device root : {device_root}")
        print(f"Device alias: {args.device_alias or '[none]'}")
        print(f"Registry    : {args.registry}")
        print(f"Project     : {project_root if project_root else '[none]'}")
        if session:
            print(f"Connection  : slot {session['slot']} ({session.get('client_id', 'client')})")
        else:
            print("Connection  : none")
        if registry_entry:
            status = registry_entry.get("status", "unknown")
            runtime_label = registry_entry.get("log_state", "unknown")
            if registry_entry.get("boot_mode_active"):
                runtime_label = "boot"
            elif registry_entry.get("boot_mode_request"):
                runtime_label = "boot-request"
            slots = registry_entry.get("slots", [])
            print(f"Device state: status={status} runtime={runtime_label} slots={_format_slot_usage(slots)}")
        else:
            print("[info] Device not found in registry right now.")
        print(f"Live stream : {'enabled' if args.live_enabled else 'disabled'}")
        for key in sorted(actions):
            print(f"{key}. {actions[key][0]}")
        print("13. Change project")
        print("14. Exit")

        choice = input("Select option: ").strip()
        if choice == "14":
            print("Bye.")
            break
        if choice == "13":
            name, path = select_project()
            if name and path:
                args.project_name = name
                project_root = path
            else:
                print("[warn] project selection aborted.")
            continue
        action = actions.get(choice)
        if not action:
            print("Unknown option, try again.")
            continue
        result = action[1]()
        if isinstance(result, Path):
            device_root = result
            continue
        if result is False:
            print("[warn] action skipped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive SysAdmin helper menu")
    parser.add_argument("--device-root", type=Path)
    parser.add_argument("--device-alias")
    parser.add_argument("--project-name", help="Project name inside 'projects/' (omit to pick interactively)")
    parser.add_argument("--project-root", type=Path, help="Explicit project root (skip picker)")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--live-port", type=int, help="Live stream TCP port (defaults to project/sysadmin config)")
    parser.add_argument("--discovery-address")
    parser.add_argument("--discovery-port", type=int)
    parser.add_argument("--discovery-interval", type=float, default=1.0)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--devices-dir", type=Path, help="Optional sandbox path for FindSys (omit for pure discovery)")
    parser.add_argument("--config-path", type=Path, help="Override config path (defaults to project artefact)")
    parser.add_argument("--log-layout-path", type=Path, help="Override log layout path (defaults to project artefact)")
    parser.add_argument("--include-user-modules", action="store_true", help="Include user modules when cloning projects")
    parser.add_argument("--no-watchdog", action="store_true", help="Disable session watchdog/heartbeat loop")
    parser.add_argument("--enable-live", action="store_true", help="Enable live streaming/dynamic table push for this session")
    parser.add_argument("--disable-live", action="store_true", help="Disable live streaming even if configs enable it")
    parser.add_argument("--no-gui", action="store_true", help="Disable auto-launching the live GUI after connect")
    args = parser.parse_args()
    args.device_id = None

    def _resolve_path(value: Path) -> Path:
        return value if value.is_absolute() else Path.cwd() / value

    sysadmin_config = load_sysadmin_config()

    if args.registry:
        args.registry = _resolve_path(args.registry)
    else:
        args.registry = Path(sysadmin_config["paths"]["registry"]).resolve()

    project_root: Optional[Path] = None
    if args.project_root:
        project_root = _resolve_path(args.project_root)
        if not args.project_name:
            args.project_name = project_root.name
    elif args.project_name:
        candidate = PROJECTS_DIR / args.project_name
        if candidate.exists():
            project_root = candidate.resolve()
        else:
            print(f"[warn] project {args.project_name} not found under {PROJECTS_DIR}")
            args.project_name = None
    if project_root is None:
        if args.project_name:
            candidate = PROJECTS_DIR / args.project_name
            if candidate.exists():
                project_root = candidate.resolve()
            else:
                print(f"[warn] project {args.project_name} not found under {PROJECTS_DIR}, falling back to default.")
                args.project_name = DEFAULT_PROJECT_NAME
                project_root = DEFAULT_PROJECT_ROOT
        else:
            args.project_name = DEFAULT_PROJECT_NAME
            project_root = DEFAULT_PROJECT_ROOT

    project_config = load_project_config(project_root)
    project_network = project_config["network"]
    sysadmin_network = sysadmin_config["network"]

    config_live_enabled = bool(project_network.get("live_enabled", False) and sysadmin_network.get("live_enabled", False))
    args.live_enabled = bool(args.enable_live or config_live_enabled)
    if args.disable_live:
        args.live_enabled = False
    args.auto_live_gui = not args.no_gui

    args.host = args.host or project_network.get("default_host") or sysadmin_network["default_host"]
    args.port = args.port or int(project_network.get("control_port", sysadmin_network["control_port"]))
    args.discovery_address = args.discovery_address or project_network.get("discovery_address") or sysadmin_network["discovery_address"]
    args.discovery_port = args.discovery_port or int(project_network.get("discovery_port", sysadmin_network["discovery_port"]))
    args.live_port = args.live_port or int(project_network.get("live_port", sysadmin_network.get("live_port", 9041)))

    device_root_flag = args.device_root is not None
    if args.device_root:
        device_root = _resolve_path(args.device_root)
    else:
        device_root = Path(project_config["project"]["device_root"])

    if args.devices_dir and not args.devices_dir.is_absolute():
        args.devices_dir = _resolve_path(args.devices_dir)
    if args.config_path and not args.config_path.is_absolute():
        args.config_path = _resolve_path(args.config_path)
    if args.log_layout_path and not args.log_layout_path.is_absolute():
        args.log_layout_path = _resolve_path(args.log_layout_path)

    args.device_root_locked = device_root_flag
    start_findsys_monitor(args.registry, args.devices_dir if args.devices_dir else None)
    start_session_watchdog(args.registry, SESSIONS_FILE, enabled=not args.no_watchdog)
    if args.device_alias:
        device_root = ensure_device_alias(args, device_root)

    def _auto_disconnect() -> None:
        if not args.device_alias:
            return
        session = get_active_session(args.device_id or args.device_alias)
        if session:
            run_device_control("disconnect", args, capture_output=True)

    atexit.register(_auto_disconnect)

    show_menu(device_root, project_root, args)


def sync_session_state(args, entry: Optional[dict]) -> tuple[Optional[dict], Optional[dict]]:
    session = get_active_session(args.device_id or args.device_alias)
    if not session:
        if entry:
            return None, entry
        return None, entry
    if getattr(args, "no_watchdog", False):
        return session, entry
    valid = False
    reason = ""
    if entry:
        slot_id = session.get("slot")
        client_id = (session.get("client_id") or "").lower()
        for slot in entry.get("slots", []):
            if int(slot.get("id", -1)) == int(slot_id) and slot.get("occupied"):
                slot_client = (slot.get("client_id") or "").lower()
                if not client_id or client_id == slot_client:
                    valid = True
                    break
        if not valid:
            reason = "slot released by device"
    if not entry:
        valid = False
        reason = "device missing from registry"
    if not valid:
        key = args.device_id or args.device_alias
        if key:
            remaining = decrement_session(key, SESSIONS_FILE)
            if remaining is None or remaining <= 0:
                clear_session(key, SESSIONS_FILE)
                detail = reason or "session invalidated"
                print(f"[warn] connection lost ({detail}) - please reconnect.")
                log_event(
                    "session_invalidated",
                    device=key,
                    reason=detail,
                    registry_missing=entry is None,
                )
                return None, entry
        return session, entry
    key = args.device_id or args.device_alias
    if key:
        touch_session(key, SESSIONS_FILE)
    return session, entry


if __name__ == "__main__":
    main()
