from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from device_state import load_device_info, load_network_info, update_network_info
from runtime_state import load_runtime_state
from connection_state import merged_slots
from spi_comm.status_store import load_stm_status

SCRIPT_PATH = Path(__file__).resolve()
PROJECT_ROOT = SCRIPT_PATH.parents[2]
REPO_ROOT = SCRIPT_PATH.parents[4]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from config_loader import load_project_config  # type: ignore

PROJECT_CONFIG = load_project_config(PROJECT_ROOT)
PROJECT_NETWORK = PROJECT_CONFIG["network"]
DEFAULT_DEVICE_ROOT = Path(PROJECT_CONFIG["project"]["device_root"])
DEFAULT_MULTICAST = PROJECT_NETWORK["discovery_address"]
DEFAULT_PORT = PROJECT_NETWORK["discovery_port"]


def build_payload(device_root: Path) -> dict:
    info = load_device_info(device_root)
    network = load_network_info(device_root)
    runtime = load_runtime_state(device_root)
    stm = load_stm_status(device_root)
    fallback_host = PROJECT_NETWORK["default_host"]
    fallback_port = PROJECT_NETWORK["control_port"]
    fallback_live_port = PROJECT_NETWORK.get("live_port", 9041)
    payload = {
        "device_id": info.get("device_id", device_root.name),
        "alias": network.get("alias", info.get("device_name", device_root.name)),
        "project": info.get("project", "unknown"),
        "ip": network.get("ip", network.get("host_ip", fallback_host)),
        "host_ip": network.get("host_ip", fallback_host),
        "port": network.get("port", fallback_port),
        "live_port": network.get("live_port", fallback_live_port),
        "receiver_status": network.get("receiver_status", "unknown"),
        "device_root": str(device_root),
        "slots": _safe_slots(device_root),
        "last_deploy": info.get("last_deploy", "n/a"),
        "log_state": runtime.get("log_state", "idle"),
        "boot_mode_active": runtime.get("boot_mode_active", False),
        "boot_mode_request": runtime.get("boot_mode_request", False),
        "logging_enabled": runtime.get("logging_enabled", False),
    }
    if stm:
        payload["stm_available"] = bool(stm.get("enabled", False))
        can = stm.get("can") if isinstance(stm.get("can"), dict) else {}
        payload["can_supported"] = bool(can)
        payload["can_enabled"] = bool(can.get("enabled", False)) if can else False
        payload["can_fd_supported"] = bool(can.get("allow_can_fd", False)) if can else False
        payload["runtime_state"] = (stm.get("last_status") or {}).get("state", runtime.get("log_state", "idle"))
    return payload


def _safe_slots(device_root: Path) -> list:
    try:
        return merged_slots(device_root)
    except Exception:
        return []


def _send_payload(device_root: Path, address: str, port: int, sock: socket.socket) -> None:
    payload = build_payload(device_root)
    payload["timestamp"] = datetime.now(timezone.utc).isoformat()
    data = json.dumps(payload).encode("utf-8")
    sock.sendto(data, (address, port))


def send_discovery(device_root: Path, address: str, port: int, interval: float) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    if _is_multicast(address):
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
    else:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    while True:
        _send_payload(device_root, address, port, sock)
        time.sleep(interval)


def send_discovery_once(device_root: Path, address: str, port: int) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        if _is_multicast(address):
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        _send_payload(device_root, address, port, sock)
    finally:
        sock.close()


def _is_multicast(address: str) -> bool:
    try:
        first = int(address.split(".")[0])
        return 224 <= first <= 239
    except Exception:
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="Discovery sender prototype")
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT)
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
