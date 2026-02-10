#!/usr/bin/env python3
from __future__ import annotations

import argparse
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from config_loader import load_project_config, load_sysadmin_config, get_default_project_info  # type: ignore
from sysadmin.scripts.findsys_helpers import start_findsys_monitor, start_session_watchdog  # type: ignore


def main() -> None:
    parser = argparse.ArgumentParser(description="SysAdmin BIOS-style TUI")
    parser.add_argument("--device-root", type=Path)
    parser.add_argument("--device-alias")
    parser.add_argument("--project-name")
    parser.add_argument("--project-root", type=Path)
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--live-port", type=int)
    parser.add_argument("--config-path", type=Path)
    parser.add_argument("--log-layout-path", type=Path)
    parser.add_argument("--no-watchdog", action="store_true")
    parser.add_argument("--no-findsys", action="store_true")
    parser.add_argument("--no-gui", action="store_true", help="Disable auto-launching the live GUI after connect")
    args = parser.parse_args()

    sysadmin_config = load_sysadmin_config()
    default_project_name, default_project_root = get_default_project_info()

    project_root = None
    if args.project_root:
        project_root = args.project_root if args.project_root.is_absolute() else Path.cwd() / args.project_root
    elif args.project_name:
        candidate = REPO_ROOT / "projects" / args.project_name
        if candidate.exists():
            project_root = candidate.resolve()
    if project_root is None:
        project_root = default_project_root
        args.project_name = default_project_name

    project_config = load_project_config(project_root)
    project_network = project_config["network"]
    sysadmin_network = sysadmin_config["network"]
    layout_cfg = sysadmin_config.get("layout", {})

    registry = args.registry or Path(sysadmin_config["paths"]["registry"])
    registry = registry if registry.is_absolute() else Path.cwd() / registry

    host = args.host or project_network.get("default_host") or sysadmin_network["default_host"]
    port = args.port or int(project_network.get("control_port", sysadmin_network["control_port"]))
    live_port = args.live_port or int(project_network.get("live_port", sysadmin_network.get("live_port", 9041)))

    device_root = args.device_root or Path(project_config["project"]["device_root"])
    device_root = device_root if device_root.is_absolute() else Path.cwd() / device_root

    config_path = args.config_path or (project_root / "artefacts" / "configs" / "default.toml")
    log_layout_path = args.log_layout_path or (project_root / "artefacts" / "log_layouts" / "default.toml")
    if not config_path.is_absolute():
        config_path = Path.cwd() / config_path
    if not log_layout_path.is_absolute():
        log_layout_path = Path.cwd() / log_layout_path

    if not args.no_findsys:
        start_findsys_monitor(registry)
    if not args.no_watchdog:
        start_session_watchdog(registry, REPO_ROOT / "sysadmin" / "state" / "device_sessions.toml")

    try:
        from sysadmin.tui.bios_app import BiosApp, build_context  # type: ignore
    except ImportError:
        print("[error] Textual is not installed. Install it via:")
        print("  py -3.9 -m pip install \"textual>=0.58\"")
        raise SystemExit(1)

    context = build_context(
        {
            "system_name": "SysAdmin TUI",
            "project_name": args.project_name or default_project_name,
            "project_root": str(project_root),
            "project_runtime": str(project_root / "firmware" / "runtime"),
            "registry": str(registry),
            "device_alias": args.device_alias,
            "device_id": None,
            "device_root": str(device_root),
            "host": host,
            "port": port,
            "live_port": live_port,
            "config_path": str(config_path),
            "log_layout_path": str(log_layout_path),
            "python": sys.executable,
            "live_stats_path": str(REPO_ROOT / "sysadmin" / "state" / "live_stream_stats.json"),
            "sessions_path": str(REPO_ROOT / "sysadmin" / "state" / "device_sessions.toml"),
            "auto_live_gui": not args.no_gui,
            "layout_id": layout_cfg.get("default_id", "sysadmin_default"),
            "layout_page": layout_cfg.get("default_page", "overview"),
        }
    )
    app = BiosApp(context)
    app.run()


if __name__ == "__main__":
    main()
