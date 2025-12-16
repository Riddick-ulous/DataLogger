#!/usr/bin/env python3
import argparse
import threading
import time
from pathlib import Path

from device_state import update_network_info
from discovery_sender import send_discovery
from network_receiver import DeviceContext, DeviceServer, TransferRequestHandler


def start_receiver(device_root: Path, host: str, port: int) -> tuple[DeviceServer, threading.Thread]:
    context = DeviceContext(device_root)
    context.set_receiver_status("online", host=host, port=port)
    server = DeviceServer((host, port), TransferRequestHandler, context)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def start_discovery(device_root: Path, address: str, port: int, interval: float) -> threading.Thread:
    thread = threading.Thread(target=send_discovery, args=(device_root, address, port, interval), daemon=True)
    thread.start()
    return thread


def main() -> None:
    parser = argparse.ArgumentParser(description="Simulated device power-on (receiver + discovery)")
    parser.add_argument("--device-root", type=Path, default=Path("devices/local-sim"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9030)
    parser.add_argument("--discovery-address", default="239.42.0.1")
    parser.add_argument("--discovery-port", type=int, default=42042)
    parser.add_argument("--discovery-interval", type=float, default=1.0)
    args = parser.parse_args()
    device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root

    # Ensure network config knows how to reach this instance
    update_network_info(
        device_root,
        host_ip=args.host,
        port=args.port,
        receiver_status="starting",
    )

    server, _thread = start_receiver(device_root, args.host, args.port)
    discovery_thread = start_discovery(device_root, args.discovery_address, args.discovery_port, args.discovery_interval)
    print(
        f"[power_on] Device at {device_root} running receiver on {args.host}:{args.port} "
        f"and discovery at {args.discovery_address}:{args.discovery_port}"
    )
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("[power_on] shutting down")
    finally:
        server.shutdown()
        server.server_close()
        update_network_info(device_root, receiver_status="offline")


if __name__ == "__main__":
    main()
