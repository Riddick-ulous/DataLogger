#!/usr/bin/env python3
import argparse
import sys
from pathlib import Path

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from findsys import (  # type: ignore  # noqa: E402
    DEFAULT_MULTICAST,
    DEFAULT_PORT,
    DiscoveryListener,
    FindSysRegistry,
    monitor_loop,
)
from config_loader import load_findsys_config  # type: ignore  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="FindSys - device discovery monitor")
    parser.add_argument("--devices-dir", type=Path, help="Optional sandbox scan path (omit to rely purely on discovery)")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--interval", type=float, default=1.0, help="Refresh interval (seconds)")
    parser.add_argument("--listen", help="Multicast/Broadcast address to listen on")
    parser.add_argument("--port", type=int, help="Discovery UDP port")
    parser.add_argument("--no-listen", action="store_true", help="Disable UDP listener (local filesystem only)")
    parser.add_argument("--once", action="store_true", help="Render once and exit")
    args = parser.parse_args()

    cfg = load_findsys_config()
    devices_dir = None
    if args.devices_dir:
        devices_dir = args.devices_dir if args.devices_dir.is_absolute() else Path.cwd() / args.devices_dir
    output_value = args.output or Path(cfg["listener"]["registry"])
    output_path = output_value if output_value.is_absolute() else Path.cwd() / output_value
    if output_path.exists():
        output_path.unlink()
    registry = FindSysRegistry(output_path, devices_dir)

    listen_host = args.listen or cfg["listener"]["multicast"] or DEFAULT_MULTICAST
    listen_port = args.port or int(cfg["listener"]["port"])

    listener = None
    if not args.no_listen:
        listener = DiscoveryListener(registry, host=listen_host, port=listen_port)
        listener.start()
    try:
        monitor_loop(registry, args.interval, once=args.once)
    finally:
        if listener:
            listener.stop()
        output_path.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
