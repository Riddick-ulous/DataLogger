#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from findsys import find_device  # type: ignore
from session_state import (  # type: ignore
    DEFAULT_KEYS_FILE,
    DEFAULT_SESSIONS_FILE,
    clear_session,
    find_key_entry,
    get_session,
    set_session,
)
from config_loader import load_sysadmin_config
import simple_toml  # type: ignore

DEFAULT_REGISTRY = Path("sysadmin/state/findsys_devices.toml")


def resolve_endpoint(
    *,
    device: Optional[str],
    registry: Path,
    host: str,
    port: int,
) -> Tuple[str, int, Optional[str]]:
    if device:
        entry = find_device(registry, device)
        if not entry:
            raise SystemExit(f"Device '{device}' not found in {registry}")
        resolved_host = entry.get("ip")
        if not resolved_host or resolved_host == "n/a":
            resolved_host = entry.get("host_ip", host)
        resolved_port = int(entry.get("port", port))
        device_id = entry.get("device_id", device)
        return resolved_host, resolved_port, device_id
    return host, port, None


def send_control_command(
    host: str,
    port: int,
    action: str,
    *,
    session: Optional[dict] = None,
    timeout: float = 5.0,
    **payload,
) -> dict:
    header = {"command": "control", "action": action}
    header.update(payload)
    if session:
        header["session_slot"] = session["slot"]
        header["session_token"] = session["session_token"]
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(json.dumps(header).encode("utf-8") + b"\n")
        response_line = sock.makefile("rb").readline()
    if not response_line:
        raise RuntimeError("device did not send a response")
    response = json.loads(response_line.decode("utf-8"))
    if response.get("status") != "ok":
        raise RuntimeError(response.get("message", "control command failed"))
    return response


def main() -> None:
    parser = argparse.ArgumentParser(description="Send control actions to the device receiver/runtime")
    parser.add_argument(
        "action",
        choices=[
            "status",
            "connect",
            "disconnect",
            "start_logging",
            "stop_logging",
            "pause_for_download",
        "resume_after_download",
        "clear_logs",
        "enter_boot_mode",
        "start_runtime",
        "heartbeat",
        "power_off",
        "reboot",
        "update_live_layout",
        "stm_sim_set_adc",
        "can_status",
        "can_apply_routing",
        "can_routing_status",
        "can_inject_rx",
        "can_send_tx",
        "can_set_signal",
    ],
)
    parser.add_argument("--device", help="Alias/ID from FindSys registry")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--slot", type=int, help="Slot to reserve when connecting (overrides key file)")
    parser.add_argument("--key", help="Slot key for connect (overrides key file)")
    parser.add_argument("--client-id", help="Client identifier (defaults to key file entry)")
    parser.add_argument("--keys-file", type=Path, default=DEFAULT_KEYS_FILE)
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--dynamic-table", type=Path, help="Path to dynamic table TOML for live layout streaming")
    parser.add_argument("--layout-id", help="Layout identifier when pushing a live layout")
    parser.add_argument("--page-id", help="Layout page identifier when pushing a live layout")
    parser.add_argument("--adc-channel", help="STM simulator ADC channel for stm_sim_set_adc")
    parser.add_argument("--adc-value", type=float, help="STM simulator ADC value for stm_sim_set_adc")
    parser.add_argument("--adc-values", help='JSON object for stm_sim_set_adc, e.g. {"adc0": 1.2, "adc1": 2.0}')
    parser.add_argument("--can-id", help="CAN ID for can_inject_rx/can_send_tx, e.g. 0x123")
    parser.add_argument("--data", default="", help="CAN payload hex bytes, e.g. '01 02 03 04'")
    parser.add_argument("--network", help="CAN network name for can_set_signal, e.g. can0")
    parser.add_argument("--message", help="CAN message name for can_set_signal")
    parser.add_argument("--signal", help="CAN signal name for can_set_signal")
    parser.add_argument("--value", type=float, help="Physical signal value for can_set_signal")
    parser.add_argument("--extended", action="store_true", help="Use extended 29-bit CAN ID")
    parser.add_argument("--fd", action="store_true", help="Use CAN FD frame format")
    parser.add_argument("--brs", action="store_true", help="Set CAN FD bitrate switch flag")
    parser.add_argument("--esi", action="store_true", help="Set CAN FD error state indicator flag")
    args = parser.parse_args()

    sysadmin_config = load_sysadmin_config()
    registry_path = args.registry if args.registry else Path(sysadmin_config["paths"]["registry"])
    registry = registry_path if registry_path.is_absolute() else Path.cwd() / registry_path
    sessions_path = args.sessions_file if args.sessions_file.is_absolute() else Path.cwd() / args.sessions_file
    default_host = args.host or sysadmin_config["network"]["default_host"]
    default_port = args.port or int(sysadmin_config["network"]["control_port"])
    host, port, device_id = resolve_endpoint(device=args.device, registry=registry, host=default_host, port=default_port)

    def require_device_id() -> str:
        if not device_id:
            raise SystemExit("Device alias required for this action.")
        return device_id

    try:
        if args.action == "connect":
            device_id = require_device_id()
            slot = args.slot
            key = args.key
            client_id = args.client_id
            if slot is None or not key or not client_id:
                entry = find_key_entry(device_id, keys_path=args.keys_file, slot=slot)
                if not entry:
                    raise SystemExit("No key entry found for device. Provide --slot/--key/--client-id.")
                if slot is None:
                    slot = int(entry.get("slot", 0))
                if not key:
                    key = entry.get("key")
                if not client_id:
                    client_id = entry.get("client_id", "client")
            payload = {"slot": slot, "key": key, "client_id": client_id}
            response = send_control_command(host, port, "connect", **payload)
            session = response.get("session")
            if not session:
                raise RuntimeError("device did not return session info")
            set_session(
                device_id,
                session,
                sessions_path,
                host=host,
                port=port,
                alias=args.device or device_id,
            )
            print(json.dumps(response, indent=2))
            return

        if args.action == "disconnect":
            device_id = require_device_id()
            session = get_session(device_id, sessions_path)
            if not session:
                raise SystemExit("No active session stored.")
            response = send_control_command(host, port, "disconnect", session=session)
            clear_session(device_id, sessions_path)
            print(json.dumps(response, indent=2))
            return

        if args.action == "status":
            session = get_session(device_id, sessions_path) if device_id else None
            response = send_control_command(host, port, "status", session=session)
            print(json.dumps(response, indent=2))
            return

        if args.action == "update_live_layout":
            device_id = require_device_id()
            session = get_session(device_id, sessions_path)
            if not session:
                raise SystemExit("No active session. Run 'device_control.py connect --device ...' first.")
            table_path = args.dynamic_table
            if not table_path:
                raise SystemExit("--dynamic-table is required for update_live_layout.")
            table_file = table_path if table_path.is_absolute() else Path.cwd() / table_path
            if not table_file.exists():
                raise SystemExit(f"Dynamic table file not found: {table_file}")
            table_data = simple_toml.load(table_file)
            entries = table_data.get("entries", [])
            payload = {"entries": entries}
            if args.layout_id:
                payload["layout_id"] = args.layout_id
            if args.page_id:
                payload["page_id"] = args.page_id
            response = send_control_command(
                host,
                port,
                "update_live_layout",
                session=session,
                **payload,
            )
            print(json.dumps(response, indent=2))
            return

        # Actions requiring an active session
        device_id = require_device_id()
        session = get_session(device_id, sessions_path)
        if not session:
            raise SystemExit("No active session. Run 'device_control.py connect --device ...' first.")
        payload = {}
        if args.action == "heartbeat":
            payload = {
                "client_ts": datetime.now(timezone.utc).isoformat(),
                "client_source": "device_control",
            }
        elif args.action == "stm_sim_set_adc":
            if args.adc_values:
                payload = {"values": json.loads(args.adc_values)}
            elif args.adc_channel is not None and args.adc_value is not None:
                payload = {"channel": args.adc_channel, "value": args.adc_value}
            else:
                raise SystemExit("--adc-channel/--adc-value or --adc-values is required.")
        elif args.action in {"can_inject_rx", "can_send_tx"}:
            if not args.can_id:
                raise SystemExit("--can-id is required.")
            payload = {
                "can_id": args.can_id,
                "data_hex": args.data,
                "extended": args.extended,
                "fd": args.fd,
                "brs": args.brs,
                "esi": args.esi,
            }
        elif args.action == "can_set_signal":
            if not args.network or not args.message or not args.signal or args.value is None:
                raise SystemExit("--network, --message, --signal and --value are required.")
            payload = {
                "network": args.network,
                "message": args.message,
                "signal": args.signal,
                "value": args.value,
            }
        response = send_control_command(host, port, args.action, session=session, **payload)
        if args.action == "pause_for_download":
            print(json.dumps(response, indent=2))
        elif args.action == "resume_after_download":
            print(json.dumps(response, indent=2))
        else:
            print(json.dumps(response, indent=2))
    except Exception as exc:
        raise SystemExit(f"control command failed: {exc}") from exc


if __name__ == "__main__":
    main()
