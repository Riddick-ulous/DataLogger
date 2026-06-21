#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Optional

from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Footer, Label, RichLog, Static

SCRIPT_PATH = Path(__file__).resolve()
REPO_ROOT = SCRIPT_PATH.parents[2]
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from config_loader import load_sysadmin_config  # type: ignore
from device_control import resolve_endpoint, send_control_command  # type: ignore
from session_state import DEFAULT_SESSIONS_FILE, get_session  # type: ignore

DEFAULT_DEVICE_ROOT = REPO_ROOT / "devices" / "local-sim"
CAN_LOG = "can0.log"
COLORS = {
    "bus_to_stm": "\033[32m",
    "simnode_to_bus": "\033[36m",
    "stm_to_bus": "\033[35m",
    "stm_loopback": "\033[33m",
    "error": "\033[31m",
    "info": "\033[34m",
    "reset": "\033[0m",
}


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


def _log_path(device_root: Path) -> Path:
    return device_root / "state" / "system_logs" / CAN_LOG


def _format_id(value) -> str:
    if value is None:
        return "-"
    try:
        return f"0x{int(value):X}"
    except Exception:
        return str(value)


def _format_event(event: dict, *, color: bool = True) -> str:
    direction = str(event.get("direction", "?"))
    prefix = COLORS.get(direction, COLORS["error"] if event.get("error") else "") if color else ""
    reset = COLORS["reset"] if color else ""
    timestamp = str(event.get("timestamp", ""))
    flags = []
    flags.append("EXT" if event.get("extended") else "STD")
    flags.append("FD" if event.get("fd_format") else "CAN")
    if event.get("brs"):
        flags.append("BRS")
    if event.get("esi"):
        flags.append("ESI")
    parts = [
        timestamp,
        direction,
        _format_id(event.get("can_id")),
        "/".join(flags),
        f"dlc={event.get('dlc', 0)}",
        f"len={event.get('payload_length', 0)}",
        str(event.get("data_hex", "")),
        f"status={event.get('status', '')}",
    ]
    if event.get("queue_depth") is not None:
        parts.append(f"q={event.get('queue_depth')}")
    if event.get("error"):
        parts.append(f"error={event.get('error')}")
    return f"{prefix}{' | '.join(parts)}{reset}"


def _event_key(event: dict) -> tuple:
    return (
        event.get("timestamp"),
        event.get("direction"),
        event.get("can_id"),
        event.get("data_hex"),
        event.get("status"),
        event.get("error"),
    )


class NetworkCanClient:
    def __init__(self, *, host: str, port: int, session: dict, timeout: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.session = session
        self.timeout = timeout
        self._last_status: dict = {}

    def events(self, *, limit: int, error_only: bool) -> list[dict]:
        response = send_control_command(
            self.host,
            self.port,
            "can_traffic_events",
            session=self.session,
            timeout=self.timeout,
            limit=limit,
            error_only=error_only,
        )
        can_status = response.get("can")
        if isinstance(can_status, dict):
            self._last_status = can_status
        return response.get("events", [])

    def status(self) -> dict:
        if self._last_status:
            return dict(self._last_status)
        response = send_control_command(self.host, self.port, "can_status", session=self.session, timeout=self.timeout)
        status = response.get("can", {})
        if isinstance(status, dict):
            self._last_status = status
        return status

    def clear(self) -> None:
        send_control_command(self.host, self.port, "can_traffic_clear", session=self.session, timeout=self.timeout, clear_logs=True)

    def inject_rx(self, *, can_id: str, data_hex: str, fd: bool = False, brs: bool = False, extended: bool = False) -> dict:
        return send_control_command(
            self.host,
            self.port,
            "can_inject_rx",
            session=self.session,
            timeout=self.timeout,
            can_id=can_id,
            data_hex=data_hex,
            fd=fd,
            brs=brs,
            extended=extended,
        )

    def send_tx(self, *, can_id: str, data_hex: str, fd: bool = False, brs: bool = False, extended: bool = False) -> dict:
        return send_control_command(
            self.host,
            self.port,
            "can_send_tx",
            session=self.session,
            timeout=self.timeout,
            can_id=can_id,
            data_hex=data_hex,
            fd=fd,
            brs=brs,
            extended=extended,
        )

    def set_signal(self, *, network: str, message: str, signal: str, value: float) -> dict:
        return send_control_command(
            self.host,
            self.port,
            "can_set_signal",
            session=self.session,
            timeout=self.timeout,
            network=network,
            message=message,
            signal=signal,
            value=value,
        )


class LocalFileCanClient:
    def __init__(self, *, device_root: Path) -> None:
        self.path = _log_path(device_root)

    def events(self, *, limit: int, error_only: bool) -> list[dict]:
        events = []
        if self.path.exists():
            for line in self.path.read_text(encoding="utf-8").splitlines():
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if error_only and not (event.get("error") or event.get("status") == "error"):
                    continue
                events.append(event)
        return events[-max(1, limit) :]

    def status(self) -> dict:
        return {"mode": "local-files", "log": str(self.path)}

    def clear(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("", encoding="utf-8")

    def inject_rx(self, **_kwargs) -> dict:
        raise RuntimeError("Debug frame injection is only available in network mode.")

    def send_tx(self, **_kwargs) -> dict:
        raise RuntimeError("Debug frame TX is only available in network mode.")

    def set_signal(self, **_kwargs) -> dict:
        raise RuntimeError("DBC signal TX is only available in network mode.")


def _resolve_network_client(args) -> NetworkCanClient:
    cfg = load_sysadmin_config()
    registry = _resolve(args.registry or Path(cfg["paths"]["registry"]))
    host = args.host or cfg["network"]["default_host"]
    port = args.port or int(cfg["network"]["control_port"])
    if not args.device:
        raise SystemExit("--device is required in network mode.")
    resolved_host, resolved_port, device_id = resolve_endpoint(device=args.device, registry=registry, host=host, port=port)
    if not device_id:
        raise SystemExit("Device ID could not be resolved.")
    session = get_session(device_id, _resolve(args.sessions_file))
    if not session:
        raise SystemExit("No active session. Connect to the device in SysAdmin before starting the CAN monitor.")
    return NetworkCanClient(host=resolved_host, port=resolved_port, session=session, timeout=args.timeout)


def _print_status(status: dict) -> None:
    print(
        "CAN "
        f"enabled={status.get('enabled', 'n/a')} "
        f"mode={status.get('mode', 'n/a')} "
        f"channel={status.get('channel', 'n/a')} "
        f"format={status.get('frame_format', 'n/a')} "
        f"rx={status.get('rx_queue_depth', 'n/a')}/{status.get('rx_queue_size', 'n/a')} "
        f"tx={status.get('tx_queue_depth', 'n/a')}/{status.get('tx_queue_size', 'n/a')} "
        f"rx_frames={status.get('rx_frames', 'n/a')} "
        f"tx_frames={status.get('tx_frames', 'n/a')} "
        f"ovf={status.get('rx_overflows', 'n/a')}/{status.get('tx_overflows', 'n/a')} "
        f"last_error={status.get('last_error', '')}"
    )


def _run_once(client, args) -> None:
    try:
        _print_status(client.status())
    except Exception as exc:
        print(f"CAN status unavailable: {exc}")
    events = client.events(limit=args.limit, error_only=args.error_only)
    for event in events:
        print(_format_event(event, color=not args.no_color))
    if not events:
        print("No CAN traffic events available.")


class CanMonitorApp(App):
    ENABLE_MOUSE = True
    CSS = """
    Screen {
        background: #0d1116;
        color: #d0d7de;
    }
    #top_bar {
        height: 3;
        background: #111821;
        padding: 0 1;
    }
    #title {
        width: 1fr;
        text-style: bold;
        color: #d0d7de;
    }
    #mode {
        width: 1fr;
        content-align-horizontal: right;
        color: #8b949e;
    }
    #layout {
        height: 1fr;
    }
    #left, #center, #right {
        border: tall #2b7bbb;
        background: #0b0f14;
        padding: 1 1;
    }
    #left {
        width: 24%;
    }
    #center {
        width: 56%;
    }
    #right {
        width: 20%;
    }
    #event_table {
        height: 1fr;
    }
    #status_box {
        height: 24;
        color: #9da7b3;
    }
    #message_log {
        height: 1fr;
        border: tall #1f6feb;
        background: #0b0f14;
        margin-top: 1;
    }
    .section-title {
        text-style: bold;
        color: #d0d7de;
        margin-bottom: 1;
    }
    .control-button {
        width: 100%;
        margin-bottom: 1;
    }
    """
    BINDINGS = [
        ("q", "quit", "Quit"),
        ("p", "toggle_pause", "Pause"),
        ("space", "toggle_pause", "Pause"),
        ("e", "toggle_errors", "Errors"),
        ("c", "clear_view", "Clear view"),
        ("l", "clear_logs", "Clear logs"),
        ("i", "inject_rx", "Inject RX"),
        ("t", "send_tx", "TX request"),
        ("f", "send_fd", "TX FD"),
        ("s", "send_signal", "TX signal"),
    ]

    def __init__(self, *, client, mode_label: str, args) -> None:
        super().__init__()
        self.client = client
        self.mode_label = mode_label
        self.args = args
        self.error_only = bool(args.error_only)
        self.paused = False
        self.seen: set[tuple] = set()
        self.last_error = ""
        self.last_status: dict = {}

    def compose(self) -> ComposeResult:
        with Horizontal(id="top_bar"):
            self.title_widget = Static("CAN Monitor", id="title")
            self.mode_widget = Static("", id="mode")
            yield self.title_widget
            yield self.mode_widget
        with Horizontal(id="layout"):
            with Vertical(id="left"):
                yield Label("Controls", classes="section-title")
                self.pause_button = Button("Pause", id="pause_button", classes="control-button")
                self.error_button = Button("Errors all", id="error_button", classes="control-button")
                self.clear_view_button = Button("Clear view", id="clear_view_button", classes="control-button")
                self.clear_logs_button = Button("Clear device logs", id="clear_logs_button", classes="control-button")
                yield self.pause_button
                yield self.error_button
                yield self.clear_view_button
                yield self.clear_logs_button
                yield Label("Debug Frames", classes="section-title")
                self.inject_rx_button = Button("Inject RX 0x123", id="inject_rx_button", classes="control-button")
                self.tx_request_button = Button("TX request 0x700", id="tx_request_button", classes="control-button")
                self.tx_fd_button = Button("TX FD 0x121", id="tx_fd_button", classes="control-button")
                self.tx_signal_button = Button("TX ECU_Mode=2", id="tx_signal_button", classes="control-button")
                yield self.inject_rx_button
                yield self.tx_request_button
                yield self.tx_fd_button
                yield self.tx_signal_button
            with Vertical(id="center"):
                yield Label("Traffic", classes="section-title")
                self.table = DataTable(id="event_table")
                yield self.table
            with Vertical(id="right"):
                yield Label("Status", classes="section-title")
                self.status_box = Static("", id="status_box")
                yield self.status_box
                yield Label("Messages", classes="section-title")
                self.message_log = RichLog(id="message_log", max_lines=100, wrap=True)
                yield self.message_log
        yield Footer()

    def on_mount(self) -> None:
        self.table.add_columns("Time", "Dir", "ID", "Type", "DLC", "Len", "Data", "Status/Error")
        self._update_header()
        self._update_controls()
        self.set_interval(max(float(self.args.interval), 0.1), self._poll)
        self._log_message("ready")
        self._poll()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "pause_button":
            self.action_toggle_pause()
        elif button_id == "error_button":
            self.action_toggle_errors()
        elif button_id == "clear_view_button":
            self.action_clear_view()
        elif button_id == "clear_logs_button":
            self.action_clear_logs()
        elif button_id == "inject_rx_button":
            self.action_inject_rx()
        elif button_id == "tx_request_button":
            self.action_send_tx()
        elif button_id == "tx_fd_button":
            self.action_send_fd()
        elif button_id == "tx_signal_button":
            self.action_send_signal()

    def action_toggle_pause(self) -> None:
        self.paused = not self.paused
        self._update_header()
        self._update_controls()
        self._log_message("paused" if self.paused else "resumed")

    def action_toggle_errors(self) -> None:
        self.error_only = not self.error_only
        self.action_clear_view()
        self._update_controls()
        self._log_message("errors only" if self.error_only else "all events")

    def action_clear_view(self) -> None:
        self.seen.clear()
        try:
            self.table.clear(columns=False)
        except TypeError:
            self.table.clear()
            self.table.add_columns("Time", "Dir", "ID", "Type", "DLC", "Len", "Data", "Status/Error")

    def action_clear_logs(self) -> None:
        try:
            self.client.clear()
            self.action_clear_view()
            self._log_message("device CAN logs cleared")
        except Exception as exc:
            self.last_error = str(exc)
            self._log_message(f"clear failed: {exc}", error=True)
        self._update_status()

    def action_inject_rx(self) -> None:
        self._debug_call("inject RX 0x123", self.client.inject_rx, can_id="0x123", data_hex="01 02 03 04")

    def action_send_tx(self) -> None:
        self._debug_call("TX request 0x700", self.client.send_tx, can_id="0x700", data_hex="AA")

    def action_send_fd(self) -> None:
        self._debug_call(
            "TX FD 0x121",
            self.client.send_tx,
            can_id="0x121",
            data_hex="00 01 02 03 04 05 06 07 08 09 0A 0B 0C 0D 0E 0F",
            fd=True,
            brs=True,
        )

    def action_send_signal(self) -> None:
        self._debug_call(
            "TX ECU_Mode=2",
            self.client.set_signal,
            network="can0",
            message="ECU_Control",
            signal="ECU_Mode",
            value=2.0,
        )

    def _debug_call(self, label: str, func, **kwargs) -> None:
        try:
            func(**kwargs)
            self._log_message(label)
            self._poll(force=True)
        except Exception as exc:
            self.last_error = str(exc)
            self._log_message(f"{label} failed: {exc}", error=True)
            self._update_status()

    def _poll(self, *, force: bool = False) -> None:
        if self.paused and not force:
            self._update_status()
            return
        try:
            events = self.client.events(limit=int(self.args.limit), error_only=self.error_only)
            self.last_status = self.client.status()
            self.last_error = ""
        except Exception as exc:
            events = []
            self.last_error = str(exc)
            self._log_message(f"poll failed: {exc}", error=True)
        for event in events:
            key = _event_key(event)
            if key in self.seen:
                continue
            self.seen.add(key)
            self._add_event(event)
        self._update_status()

    def _add_event(self, event: dict) -> None:
        direction = str(event.get("direction", ""))
        style = {
            "bus_to_stm": "green",
            "simnode_to_bus": "cyan",
            "stm_to_bus": "magenta",
            "stm_loopback": "yellow",
        }.get(direction, "white")
        if event.get("error") or event.get("status") == "error":
            style = "red"
        timestamp = str(event.get("timestamp", ""))
        time_label = timestamp[11:23] if len(timestamp) >= 23 else timestamp
        frame_type = "FD" if event.get("fd_format") else "CAN"
        flags = []
        if event.get("extended"):
            flags.append("EXT")
        else:
            flags.append("STD")
        if event.get("brs"):
            flags.append("BRS")
        if event.get("esi"):
            flags.append("ESI")
        if flags:
            frame_type = f"{frame_type}/{'/'.join(flags)}"
        tail = str(event.get("error") or event.get("status") or "")
        if event.get("queue_depth") is not None:
            tail = f"{tail} q={event.get('queue_depth')}".strip()
        self.table.add_row(
            time_label,
            Text(direction, style=style),
            _format_id(event.get("can_id")),
            frame_type,
            str(event.get("dlc", 0)),
            str(event.get("payload_length", 0)),
            str(event.get("data_hex", "")),
            Text(tail, style=style if event.get("error") else ""),
        )

    def _update_status(self) -> None:
        status = self.last_status or {}
        lines = [
            f"Mode: {self.mode_label}",
            f"State: {'paused' if self.paused else 'running'}",
            f"Errors: {'only' if self.error_only else 'all'}",
            "",
            f"Enabled: {status.get('enabled', 'n/a')}",
            f"CAN mode: {status.get('mode', 'n/a')}",
            f"Channel: {status.get('channel', 'n/a')}",
            f"Format: {status.get('frame_format', 'n/a')}",
            f"Classic: {status.get('allow_classic_can', 'n/a')}",
            f"CAN FD: {status.get('allow_can_fd', 'n/a')}",
            "",
            f"RX queue: {status.get('rx_queue_depth', 'n/a')}/{status.get('rx_queue_size', 'n/a')}",
            f"TX queue: {status.get('tx_queue_depth', 'n/a')}/{status.get('tx_queue_size', 'n/a')}",
            f"RX frames: {status.get('rx_frames', 'n/a')}",
            f"TX frames: {status.get('tx_frames', 'n/a')}",
            f"Overflows: rx {status.get('rx_overflows', 'n/a')} tx {status.get('tx_overflows', 'n/a')}",
            f"Loopback: {status.get('loopback_enabled', 'n/a')}",
            f"Config: {status.get('config_id', '')}",
            f"Routing: {status.get('active_routing_config_hash', '')}",
        ]
        rx_sim = status.get("rx_simulation") or status.get("can_rx_simulation") or {}
        if isinstance(rx_sim, dict) and rx_sim:
            lines.extend(
                [
                    "",
                    f"RX sim: {rx_sim.get('simulation_enabled', 'n/a')}",
                    f"Sim msgs: {rx_sim.get('simulated_messages', 'n/a')}",
                    f"Sim frames: {rx_sim.get('frames_generated', 'n/a')}",
                ]
            )
        if status.get("last_activity"):
            lines.append(f"Last activity: {status.get('last_activity')}")
        if status.get("last_error"):
            lines.append(f"CAN error: {status.get('last_error')}")
        if self.last_error:
            lines.extend(["", f"Last error: {self.last_error}"])
        self.status_box.update("\n".join(lines))
        self._update_header()

    def _update_header(self) -> None:
        enabled = self.last_status.get("enabled", "n/a") if self.last_status else "n/a"
        channel = self.last_status.get("channel", "n/a") if self.last_status else "n/a"
        self.mode_widget.update(f"{self.mode_label} | {channel} | enabled={enabled} | {'paused' if self.paused else 'live'}")

    def _update_controls(self) -> None:
        self.pause_button.label = "Resume" if self.paused else "Pause"
        self.error_button.label = "Errors only" if self.error_only else "Errors all"

    def _log_message(self, message: str, *, error: bool = False) -> None:
        style = "red" if error else "blue"
        self.message_log.write(Text(message, style=style))


def _clear_screen() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def _read_key() -> Optional[str]:
    if os.name == "nt":
        try:
            import msvcrt

            if not msvcrt.kbhit():
                return None
            return msvcrt.getwch()
        except Exception:
            return None
    return None


def _run_live(client, args) -> None:
    seen: set[tuple] = set()
    paused = False
    _clear_screen()
    print("CAN Monitor | keys: p pause | e errors | l clear logs | q quit")
    try:
        while True:
            key = (_read_key() or "").lower()
            if key == "q":
                return
            if key == "p":
                paused = not paused
            if key == "e":
                args.error_only = not args.error_only
                seen.clear()
                _clear_screen()
            if key == "l":
                client.clear()
                seen.clear()
                _clear_screen()
                print("CAN logs cleared")
            if not paused:
                try:
                    status = client.status()
                    events = client.events(limit=args.limit, error_only=args.error_only)
                except (OSError, socket.error, RuntimeError) as exc:
                    print(f"[warn] {exc}")
                    events = []
                    status = {}
                _clear_screen()
                _print_status(status)
                print("CAN Monitor | keys: p pause | e errors | l clear logs | q quit")
                for event in events:
                    key_tuple = _event_key(event)
                    seen.add(key_tuple)
                    print(_format_event(event, color=not args.no_color))
            time.sleep(max(args.interval, 0.1))
    except KeyboardInterrupt:
        return


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor STM-edge virtual CAN/CAN-FD traffic.")
    parser.add_argument("--device", help="Device alias/ID from FindSys registry. Required for network mode.")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--timeout", type=float, default=2.0)
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT, help="Device root for --local-files debug mode.")
    parser.add_argument("--local-files", action="store_true", help="Read can0.log directly. Debug-only shortcut.")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--once", action="store_true", help="Print current events once and exit.")
    parser.add_argument("--error-only", action="store_true", help="Show only CAN errors.")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    parser.add_argument("--interval", type=float, default=0.5)
    args = parser.parse_args()

    client = LocalFileCanClient(device_root=_resolve(args.device_root)) if args.local_files else _resolve_network_client(args)
    if args.once:
        _run_once(client, args)
    else:
        CanMonitorApp(client=client, mode_label="local-files" if args.local_files else "network", args=args).run()


if __name__ == "__main__":
    main()
