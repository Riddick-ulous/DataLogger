#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
FIRMWARE_RUNTIME = REPO_ROOT / "firmware" / "runtime"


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
    print(f"[warn] {path} does not exist – run the relevant build step first.")
    return False


def sync_bootloader(device_root: Path) -> None:
    cmd = [sys.executable, str(SYSADMIN_SCRIPTS / "sync_bootloader.py"), "--device-root", str(device_root)]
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


def start_power_on(device_root: Path, host: str, port: int, discovery_addr: str, discovery_port: int, discovery_interval: float) -> None:
    cmd = [
        sys.executable,
        str(FIRMWARE_RUNTIME / "power_on.py"),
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


def run_simulator(device_root: Path) -> None:
    cmd = [
        sys.executable,
        str(FIRMWARE_RUNTIME / "simulate_logging.py"),
        "--device-root",
        str(device_root),
    ]
    run_command(cmd)


def show_menu(device_root: Path, args) -> None:
    actions = {
        "1": ("Deploy project (build + artefacts)", lambda: deploy_project(device_root, args.project_name)),
        "2": ("Sync bootloader/runtime into device", lambda: sync_bootloader(device_root)),
        "3": (
            "Start device power_on (receiver + discovery)",
            lambda: start_power_on(
                device_root,
                args.host,
                args.port,
                args.discovery_address,
                args.discovery_port,
                args.discovery_interval,
            ),
        ),
        "4": (
            "Start FindSys monitor",
            lambda: start_findsys(args.registry, args.devices_dir if args.devices_dir else None),
        ),
        "5": (
            "Push config via network",
            lambda: ensure_exists(args.config_path)
            and push_file_via_network(
                args.device_alias,
                args.registry,
                source=args.config_path,
                remote_name="config.toml",
                target="artefact",
            ),
        ),
        "6": (
            "Push log layout via network",
            lambda: ensure_exists(args.log_layout_path)
            and push_file_via_network(
                args.device_alias,
                args.registry,
                source=args.log_layout_path,
                remote_name="log_layout.toml",
                target="artefact",
            ),
        ),
        "7": (
            "Push runtime via network (zip current firmware/runtime)",
            lambda: push_file_via_network(
                args.device_alias,
                args.registry,
                zip_dir=FIRMWARE_RUNTIME,
                remote_name="runtime_package.zip",
                target="runtime",
            ),
        ),
        "8": ("Run firmware simulator (simulate_logging)", lambda: run_simulator(device_root)),
    }

    while True:
        print("\n=== SysAdmin Menu ===")
        print(f"Device root : {device_root}")
        print(f"Device alias: {args.device_alias}")
        print(f"Registry    : {args.registry}")
        for key in sorted(actions):
            print(f"{key}. {actions[key][0]}")
        print("9. Exit")

        choice = input("Select option: ").strip()
        if choice == "9":
            print("Bye.")
            break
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
    parser.add_argument("--project-name", default="demo_project")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9030)
    parser.add_argument("--discovery-address", default="239.42.0.1")
    parser.add_argument("--discovery-port", type=int, default=42042)
    parser.add_argument("--discovery-interval", type=float, default=1.0)
    parser.add_argument("--registry", type=Path, default=REPO_ROOT / "sysadmin" / "state" / "findsys_devices.toml")
    parser.add_argument("--devices-dir", type=Path, help="Optional sandbox path for FindSys (omit for pure discovery)")
    parser.add_argument("--config-path", type=Path, default=REPO_ROOT / "sysadmin" / "build" / "config.toml")
    parser.add_argument("--log-layout-path", type=Path, default=REPO_ROOT / "sysadmin" / "build" / "log_layout.toml")
    args = parser.parse_args()

    device_root = args.device_root if args.device_root.is_absolute() else (Path.cwd() / args.device_root)
    show_menu(device_root, args)


if __name__ == "__main__":
    main()
