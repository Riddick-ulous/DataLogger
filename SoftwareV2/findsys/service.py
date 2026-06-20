from __future__ import annotations

import json
import re
import socket
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parent.parent
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

import simple_toml  # type: ignore
from config_loader import get_default_project_info, load_findsys_config  # type: ignore

_default_project_name, _default_project_root = get_default_project_info()
DEFAULT_RUNTIME = _default_project_root / "firmware" / "runtime"
if DEFAULT_RUNTIME.exists() and str(DEFAULT_RUNTIME) not in sys.path:
    sys.path.append(str(DEFAULT_RUNTIME))

from connection_state import merged_slots  # type: ignore

_findsys_config = load_findsys_config()
DEFAULT_MULTICAST = _findsys_config["listener"]["multicast"]
DEFAULT_PORT = int(_findsys_config["listener"]["port"])
ANSI_RESET = "\033[0m"
ANSI_GREEN = "\033[32m"
ANSI_RED = "\033[31m"
ANSI_DIM = "\033[2m"
ANSI_CLEAR = "\033[2J\033[H"
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _toml_escape(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _visible_len(value: str) -> int:
    return len(ANSI_RE.sub("", value))


def _pad_cell(value: str, width: int) -> str:
    visible = _visible_len(value)
    if visible >= width:
        return value
    return value + " " * (width - visible)


def load_device_info(device_dir: Path) -> dict:
    info_path = device_dir / "state" / "device_info.json"
    if not info_path.exists():
        return {}
    return json.loads(info_path.read_text(encoding="utf-8"))


def load_network_info(device_dir: Path) -> dict:
    net_path = device_dir / "state" / "network.toml"
    if not net_path.exists():
        return {}
    data = simple_toml.load(net_path)
    if "network" in data:
        return data["network"]
    return data


def load_runtime_state(device_dir: Path) -> dict:
    state_path = device_dir / "state" / "runtime_state.toml"
    if not state_path.exists():
        return {}
    data = simple_toml.load(state_path)
    if "runtime" in data:
        return data["runtime"]
    return data


def summarize_slots(slots: List[dict]) -> str:
    if not slots:
        return "n/a"
    free = sum(1 for slot in slots if not slot.get("occupied", False))
    total = len(slots)
    in_use = []
    for slot in slots:
        if slot.get("occupied"):
            label = slot.get("label") or f"slot{slot.get('id')}"
            client = slot.get("client_id") or "unknown"
            in_use.append(f"{label}->{client}")
    summary = f"{free}/{total} free"
    if in_use:
        summary += f" (in use: {', '.join(in_use)})"
    return summary


def collect_local_devices(devices_dir: Path) -> List[dict]:
    entries: List[dict] = []
    if not devices_dir.exists():
        return entries
    for device_dir in sorted(devices_dir.iterdir()):
        if not device_dir.is_dir():
            continue
        info = load_device_info(device_dir)
        if not info:
            continue
        net = load_network_info(device_dir)
        alias = net.get("alias") or info.get("device_name") or device_dir.name
        receiver_status = net.get("receiver_status", "unknown")
        now = datetime.now(timezone.utc)
        runtime = load_runtime_state(device_dir)
        slots = []
        try:
            slots = merged_slots(device_dir)
        except Exception:
            slots = info.get("slots", [])
        entries.append(
            {
                "alias": alias,
                "device_id": info.get("device_id", device_dir.name),
                "project": info.get("project", "unknown"),
                "ip": net.get("ip", "n/a"),
                "host_ip": net.get("host_ip", "n/a"),
                "port": net.get("port", 9030),
                "live_port": net.get("live_port", 9041),
                "receiver_status": receiver_status,
                "device_root": str(device_dir),
                "slots": slots,
                "last_deploy": info.get("last_deploy", "n/a"),
                "last_seen": now.isoformat(),
                "last_seen_ts": time.time(),
                "log_state": runtime.get("log_state", "unknown"),
                "boot_mode_active": runtime.get("boot_mode_active", False),
                "boot_mode_request": runtime.get("boot_mode_request", False),
                "logging_enabled": runtime.get("logging_enabled", False),
                "source": "local",
            }
        )
    return entries


class FindSysRegistry:
    def __init__(self, output_path: Path, devices_dir: Optional[Path] = None):
        self.devices_dir = devices_dir
        self.output_path = output_path
        self.entries: Dict[str, dict] = {}
        self.lock = threading.Lock()

    def update_local(self) -> None:
        if not self.devices_dir:
            return
        entries = collect_local_devices(self.devices_dir)
        with self.lock:
            for entry in entries:
                self.entries[entry["device_id"]] = entry

    def update_from_packet(self, payload: dict) -> None:
        device_id = payload.get("device_id")
        if not device_id:
            return
        alias = payload.get("alias") or device_id
        entry = {
            "alias": alias,
            "device_id": device_id,
            "project": payload.get("project", "unknown"),
            "ip": payload.get("ip", payload.get("host_ip", "n/a")),
            "host_ip": payload.get("host_ip", "n/a"),
            "port": payload.get("port", 9030),
            "live_port": payload.get("live_port", 9041),
            "receiver_status": payload.get("receiver_status", "unknown"),
            "device_root": payload.get("device_root", ""),
            "slots": payload.get("slots", []),
            "last_deploy": payload.get("last_deploy", "n/a"),
            "last_seen": datetime.now(timezone.utc).isoformat(),
            "last_seen_ts": time.time(),
            "log_state": payload.get("log_state", "unknown"),
            "boot_mode_active": payload.get("boot_mode_active", False),
            "boot_mode_request": payload.get("boot_mode_request", False),
            "logging_enabled": payload.get("logging_enabled", False),
            "stm_available": payload.get("stm_available", False),
            "source": "network",
        }
        with self.lock:
            self.entries[device_id] = entry

    def snapshot(self) -> List[dict]:
        with self.lock:
            return sorted(self.entries.values(), key=lambda item: item["alias"])

    def write_registry(self, status_timeout: float = 5.0) -> List[dict]:
        entries = self.snapshot()
        now = time.time()
        lines = []
        for entry in entries:
            status = self._compute_status(entry, now, status_timeout)
            entry["status"] = status
            entry["is_active"] = status == "active"
            lines.append("[[devices]]")
            lines.append(f"alias = {_toml_escape(entry['alias'])}")
            lines.append(f"device_id = {_toml_escape(entry['device_id'])}")
            lines.append(f"project = {_toml_escape(entry['project'])}")
            lines.append(f"ip = {_toml_escape(entry['ip'])}")
            lines.append(f"host_ip = {_toml_escape(entry['host_ip'])}")
            lines.append(f"port = {entry['port']}")
            if entry.get("live_port"):
                lines.append(f"live_port = {int(entry['live_port'])}")
            lines.append(f"device_root = {_toml_escape(entry['device_root'])}")
            lines.append(f"receiver_status = {_toml_escape(entry['receiver_status'])}")
            lines.append(f"last_seen = {_toml_escape(entry['last_seen'])}")
            lines.append(f"log_state = {_toml_escape(entry.get('log_state', 'unknown'))}")
            lines.append(f"boot_mode_active = {'true' if entry.get('boot_mode_active') else 'false'}")
            lines.append(f"boot_mode_request = {'true' if entry.get('boot_mode_request') else 'false'}")
            lines.append(f"logging_enabled = {'true' if entry.get('logging_enabled') else 'false'}")
            lines.append(f"stm_available = {'true' if entry.get('stm_available') else 'false'}")
            lines.append(f"status = {_toml_escape(status)}")
            lines.append(f"is_active = {'true' if entry['is_active'] else 'false'}")
            for slot in entry.get("slots", []):
                lines.append("[[device_slots]]")
                lines.append(f"device_id = {_toml_escape(entry['device_id'])}")
                lines.append(f"id = {int(slot.get('id', -1))}")
                label = slot.get("label", "")
                if label:
                    lines.append(f"label = {_toml_escape(label)}")
                lines.append(f"mode = {_toml_escape(slot.get('mode', 'ro'))}")
                lines.append(f"occupied = {'true' if slot.get('occupied') else 'false'}")
                client_id = slot.get("client_id", "")
                if client_id:
                    lines.append(f"client_id = {_toml_escape(client_id)}")
                session = slot.get("session_token", "")
                if session:
                    lines.append(f"session_token = {_toml_escape(session)}")
                updated = slot.get("updated", "")
                if updated:
                    lines.append(f"updated = {_toml_escape(updated)}")
                lines.append("")
            lines.append("")
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self.output_path.write_text("\n".join(lines), encoding="utf-8")
        return entries

    @staticmethod
    def _compute_status(entry: dict, now: float, timeout: float) -> str:
        last_seen_ts = entry.get("last_seen_ts")
        if not last_seen_ts:
            return "unknown"
        if now - last_seen_ts <= max(timeout, 1.0):
            return "active"
        return "offline"


class DiscoveryListener(threading.Thread):
    def __init__(self, registry: FindSysRegistry, host: str = DEFAULT_MULTICAST, port: int = DEFAULT_PORT):
        super().__init__(daemon=True)
        self.registry = registry
        self.host = host
        self.port = port
        self._stop_event = threading.Event()

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        bind_host = "" if self._is_multicast(self.host) else self.host
        sock.bind((bind_host, self.port))
        if self._is_multicast(self.host):
            group = socket.inet_aton(self.host)
            mreq = group + socket.inet_aton("0.0.0.0")
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        sock.settimeout(1.0)
        while not self._stop_event.is_set():
            try:
                data, _addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                payload = json.loads(data.decode("utf-8"))
            except json.JSONDecodeError:
                continue
            self.registry.update_from_packet(payload)
        sock.close()

    @staticmethod
    def _is_multicast(address: str) -> bool:
        try:
            first = int(address.split(".")[0])
            return 224 <= first <= 239
        except Exception:
            return False


def _format_status(entry: dict) -> str:
    status = entry.get("status", "unknown").lower()
    label = status.upper()
    if status == "active":
        return f"{ANSI_GREEN}{label}{ANSI_RESET}"
    if status == "offline":
        return f"{ANSI_RED}{label}{ANSI_RESET}"
    return f"{ANSI_DIM}{label}{ANSI_RESET}"


def _runtime_status_label(entry: dict) -> str:
    boot_mode = entry.get("boot_mode_active", False)
    if boot_mode:
        label = "BOOT-REQ" if entry.get("boot_mode_request") else "BOOT"
        return f"{ANSI_RED}{label}{ANSI_RESET}"
    if entry.get("boot_mode_request"):
        return f"{ANSI_DIM}BOOT-REQ{ANSI_RESET}"
    state = entry.get("log_state", "unknown")
    if state == "logging":
        return f"{ANSI_GREEN}LOGGING{ANSI_RESET}"
    if state == "downloading":
        return f"{ANSI_DIM}DOWNLOAD{ANSI_RESET}"
    return state.upper()


def render_table(entries: List[dict]) -> str:
    headers = ["Status", "Alias", "Device", "IP", "Port", "Project", "Receiver", "Runtime", "Slots", "Last Deploy", "Last Seen"]
    rows = []
    for entry in entries:
        rows.append(
            [
                _format_status(entry),
                entry["alias"],
                entry["device_id"],
                entry["ip"],
                str(entry["port"]),
                entry["project"],
                entry["receiver_status"],
                _runtime_status_label(entry),
                summarize_slots(entry.get("slots", [])),
                entry["last_deploy"],
                entry.get("last_seen", "n/a"),
            ]
        )
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], _visible_len(str(cell)))
    header_line = "  ".join(_pad_cell(h, widths[idx]) for idx, h in enumerate(headers))
    lines = [header_line, "-" * len(header_line)]
    for row in rows:
        formatted = [_pad_cell(str(cell), widths[idx]) for idx, cell in enumerate(row)]
        lines.append("  ".join(formatted))
    return "\n".join(lines)


def monitor_loop(registry: FindSysRegistry, interval: float, once: bool = False) -> None:
    timeout = interval * 5 if interval > 0 else 5.0
    try:
        while True:
            registry.update_local()
            entries = registry.write_registry(status_timeout=timeout)
            print(ANSI_CLEAR, end="")
            print(render_table(entries))
            if once:
                break
            time.sleep(interval)
    except KeyboardInterrupt:
        pass


def load_registry(registry_path: Path) -> List[dict]:
    if not registry_path.exists():
        return []
    data = simple_toml.load(registry_path)
    devices = data.get("devices", [])
    slot_map: dict[str, List[dict]] = {}
    for slot in data.get("device_slots", []):
        device_id = slot.get("device_id")
        if not device_id:
            continue
        slot_copy = dict(slot)
        slot_copy.pop("device_id", None)
        slot_map.setdefault(device_id, []).append(slot_copy)
    for entry in devices:
        dev_id = entry.get("device_id")
        if dev_id and dev_id in slot_map:
            entry["slots"] = slot_map[dev_id]
    return devices


def find_device(registry_path: Path, alias_or_id: str) -> Optional[dict]:
    alias_or_id = alias_or_id.lower()
    for device in load_registry(registry_path):
        if device.get("alias", "").lower() == alias_or_id or device.get("device_id", "").lower() == alias_or_id:
            return device
    return None
