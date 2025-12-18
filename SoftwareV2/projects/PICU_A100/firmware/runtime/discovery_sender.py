from __future__ import annotations

import argparse
import json
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from device_state import load_device_info, load_network_info, update_network_info
from runtime_state import load_runtime_state
from connection_state import merged_slots

DEFAULT_MULTICAST = "239.42.0.1"
DEFAULT_PORT = 42042


def build_payload(device_root: Path) -> dict:
    info = load_device_info(device_root)
    network = load_network_info(device_root)
    runtime = load_runtime_state(device_root)
    payload = {
        "device_id": info.get("device_id", device_root.name),
        "alias": network.get("alias", info.get("device_name", device_root.name)),
        "project": info.get("project", "unknown"),
        "ip": network.get("ip", network.get("host_ip", "127.0.0.1")),
        "host_ip": network.get("host_ip", "127.0.0.1"),
        "port": network.get("port", 9030),
        "receiver_status": network.get("receiver_status", "unknown"),
        "device_root": str(device_root),
        "slots": merged_slots(device_root),
        "last_deploy": info.get("last_deploy", "n/a"),
        "log_state": runtime.get("log_state", "idle"),
        "boot_mode_active": runtime.get("boot_mode_active", False),
        "boot_mode_request": runtime.get("boot_mode_request", False),
        "logging_enabled": runtime.get("logging_enabled", False),
    }
    return payload


def send_discovery(device_root: Path, address: str, port: int, interval: float) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    if _is_multicast(address):
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    while True:
        payload = build_payload(device_root)
        payload["timestamp"] = datetime.now(timezone.utc).isoformat()
        data = json.dumps(payload).encode("utf-8")
        sock.sendto(data, (address, port))
        time.sleep(interval)


def _is_multicast(address: str) -> bool:
    try:
        first = int(address.split(".")[0])
        return 224 <= first <= 239
    except Exception:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Discovery sender prototype")
    parser.add_argument("--device-root", type=Path, default=Path("devices/local-sim"))
    parser.add_argument("--address", default=DEFAULT_MULTICAST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--interval", type=float, default=1.0)
    args = parser.parse_args()
    device_root = args.device_root if args.device_root.is_absolute() else Path.cwd() / args.device_root
    try:
        send_discovery(device_root, args.address, args.port, args.interval)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
