#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
PROJECTS_DIR = REPO_ROOT / "projects"
DEFAULT_PROJECT_NAME = "PICU_A100"
DEFAULT_REGISTRY = REPO_ROOT / "sysadmin" / "state" / "findsys_devices.toml"

try:
    from deploy_project import run_build as run_build_pipeline  # type: ignore
except Exception:  # pragma: no cover - optional import
    run_build_pipeline = None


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


def deploy_project(device_root: Path, project: str) -> None:
    cmd = [
        sys.executable,
        str(SYSADMIN_SCRIPTS / "deploy_project.py"),
        "--project",
        project,
        "--device-root",
        str(device_root),
    ]
    run_command(cmd)


def start_power_on(device_root: Path, host: str, port: int, discovery_addr: str, discovery_port: int, discovery_interval: float, runtime_root: Path) -> None:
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
        "--discovery-address",
        discovery_addr,
        "--discovery-port",
        str(discovery_port),
        "--discovery-interval",
        str(discovery_interval),
    ]
    launch_detached(cmd, "power_on.py")


def start_findsys(output_path: Path, devices_dir: Path | None) -> None:
    cmd = [sys.executable, str(SYSADMIN_SCRIPTS / "findsys.py"), "--output", str(output_path)]
    if devices_dir is not None:
        cmd.extend(["--devices-dir", str(devices_dir)])
    launch_detached(cmd, "findsys.py")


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


def select_project() -> tuple[str, Path]:
    projects = [p for p in PROJECTS_DIR.iterdir() if p.is_dir() and (p / "firmware" / "runtime").exists()]
    projects.sort()
    if not projects:
        print(f"[warn] no projects found in {PROJECTS_DIR}")
        return DEFAULT_PROJECT_NAME, PROJECTS_DIR / DEFAULT_PROJECT_NAME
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
    while True:
        actions = {
            "1": ("Deploy project (build + copy artefacts)", lambda: deploy_project(device_root, args.project_name)),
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


def show_menu(device_root: Path, project_root: Path, args) -> None:
    while True:
        project_runtime = project_root / "firmware" / "runtime"
        config_path = args.config_path or (project_root / "artefacts" / "configs" / "default.toml")
        log_path = args.log_layout_path or (project_root / "artefacts" / "log_layouts" / "default.toml")

        actions = {
            "1": ("Build artefacts (no copy)", build_project_artifacts),
            "2": (
                "Start device power_on (receiver + discovery)",
                lambda: start_power_on(
                    device_root,
                    args.host,
                    args.port,
                    args.discovery_address,
                    args.discovery_port,
                    args.discovery_interval,
                    project_runtime,
                ),
            ),
            "3": (
                "Start FindSys monitor",
                lambda: start_findsys(args.registry, args.devices_dir if args.devices_dir else None),
            ),
            "4": (
                "Push config via network",
                lambda: ensure_exists(config_path)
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
                lambda: ensure_exists(log_path)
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
                lambda: ensure_exists(project_runtime)
                and push_file_via_network(
                    args.device_alias,
                    args.registry,
                    zip_dir=project_runtime,
                    remote_name="runtime_package.zip",
                    target="runtime",
                ),
            ),
            "7": ("Run firmware simulator (simulate_logging)", lambda: run_simulator(device_root, project_runtime)),
            "8": (
                "Create new project workspace",
                lambda: create_project_workspace(args.include_user_modules),
            ),
            "9": ("Debug options (direct file copy)", lambda: debug_menu(device_root, project_runtime, args)),
        }

        print("\n=== SysAdmin Menu ===")
        print(f"Device root : {device_root}")
        print(f"Device alias: {args.device_alias}")
        print(f"Registry    : {args.registry}")
        print(f"Project     : {project_root}")
        for key in sorted(actions):
            print(f"{key}. {actions[key][0]}")
        print("10. Change project")
        print("11. Exit")

        choice = input("Select option: ").strip()
        if choice == "11":
            print("Bye.")
            break
        if choice == "10":
            args.project_name, project_root = select_project()
            continue
        action = actions.get(choice)
        if not action:
            print("Unknown option, try again.")
            continue
        result = action[1]()
        if result is False:
            print("[warn] action skipped.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive SysAdmin helper menu")
    parser.add_argument("--device-root", type=Path, default=REPO_ROOT / "devices" / "local-sim")
    parser.add_argument("--device-alias", default="local-sim")
    parser.add_argument("--project-name", help="Project name inside 'projects/' (omit to pick interactively)")
    parser.add_argument("--project-root", type=Path, help="Explicit project root (skip picker)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9030)
    parser.add_argument("--discovery-address", default="239.42.0.1")
    parser.add_argument("--discovery-port", type=int, default=42042)
    parser.add_argument("--discovery-interval", type=float, default=1.0)
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--devices-dir", type=Path, help="Optional sandbox path for FindSys (omit for pure discovery)")
    parser.add_argument("--config-path", type=Path, help="Override config path (defaults to project artefact)")
    parser.add_argument("--log-layout-path", type=Path, help="Override log layout path (defaults to project artefact)")
    parser.add_argument("--include-user-modules", action="store_true", help="Include user modules when cloning projects")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root
    if args.project_root:
        project_root = args.project_root if args.project_root.is_absolute() else Path.cwd() / args.project_root
        if not args.project_name:
            args.project_name = project_root.name
    elif args.project_name:
        project_root = PROJECTS_DIR / args.project_name
    else:
        args.project_name, project_root = select_project()
    if not project_root.exists():
        print(f"[warn] project root {project_root} not found; run option 9 to create it.")
    args.registry = args.registry if args.registry.is_absolute() else Path.cwd() / args.registry
    if args.devices_dir and not args.devices_dir.is_absolute():
        args.devices_dir = Path.cwd() / args.devices_dir
    if args.config_path and not args.config_path.is_absolute():
        args.config_path = Path.cwd() / args.config_path
    if args.log_layout_path and not args.log_layout_path.is_absolute():
        args.log_layout_path = Path.cwd() / args.log_layout_path

    show_menu(device_root, project_root, args)


if __name__ == "__main__":
    main()
