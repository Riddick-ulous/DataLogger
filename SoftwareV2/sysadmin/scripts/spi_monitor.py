#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, Optional

from rich.text import Text
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Footer, Label, ListItem, ListView, RichLog, Static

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
LOG_FILES = {
    "SPI0_CONTROL": "spi0_control.log",
    "SPI1_DATA": "spi1_data.log",
    "SPI2_SERVICE": "spi2_service.log",
}
SPI_BUSES = ("SPI0_CONTROL", "SPI1_DATA", "SPI2_SERVICE")
BUS_ALIASES = {
    "0": "SPI0_CONTROL",
    "SPI0": "SPI0_CONTROL",
    "CONTROL": "SPI0_CONTROL",
    "SPI0_CONTROL": "SPI0_CONTROL",
    "1": "SPI1_DATA",
    "SPI1": "SPI1_DATA",
    "DATA": "SPI1_DATA",
    "SPI1_DATA": "SPI1_DATA",
    "2": "SPI2_SERVICE",
    "SPI2": "SPI2_SERVICE",
    "SERVICE": "SPI2_SERVICE",
    "SPI2_SERVICE": "SPI2_SERVICE",
    "A": "ALL",
    "ALL": "ALL",
}
COLORS = {
    "tx": "\033[36m",
    "rx": "\033[32m",
    "error": "\033[31m",
    "warn": "\033[33m",
    "info": "\033[34m",
    "reset": "\033[0m",
}


def _resolve(path: Path) -> Path:
    return path if path.is_absolute() else REPO_ROOT / path


def _normalize_bus(value: str) -> str:
    key = str(value or "ALL").strip().upper()
    return BUS_ALIASES.get(key, "ALL")


def _format_hz(value) -> str:
    try:
        hz = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if hz >= 1_000_000:
        return f"{hz / 1_000_000:.1f} MHz"
    if hz >= 1_000:
        return f"{hz / 1_000:.1f} kHz"
    return f"{hz:.0f} Hz"


def _format_pct(value) -> str:
    try:
        return f"{float(value):.2f}%"
    except (TypeError, ValueError):
        return "n/a"


def _format_rate(value) -> str:
    try:
        rate = float(value)
    except (TypeError, ValueError):
        return "n/a"
    if rate >= 1024.0:
        return f"{rate / 1024.0:.2f} MB/s"
    return f"{rate:.2f} KB/s"


def _format_age(value) -> str:
    try:
        return f"{float(value):.1f}s"
    except (TypeError, ValueError):
        return "n/a"


def _short_bus(bus: str) -> str:
    return {"SPI0_CONTROL": "SPI0", "SPI1_DATA": "SPI1", "SPI2_SERVICE": "SPI2"}.get(bus, bus)


def _log_paths(device_root: Path) -> Dict[str, Path]:
    log_dir = device_root / "state" / "system_logs"
    return {bus: log_dir / filename for bus, filename in LOG_FILES.items()}


def _format_event(event: dict, *, color: bool = True, raw: bool = False) -> str:
    direction = str(event.get("direction", "?"))
    prefix = COLORS.get(direction, "") if color else ""
    reset = COLORS["reset"] if color else ""
    bus = event.get("bus", "?")
    command = event.get("command") or "?"
    status = event.get("status") or "-"
    seq = event.get("sequence_number")
    payload_len = event.get("payload_length", 0)
    latency = event.get("latency_ms")
    error = event.get("error") or ""
    parts = [
        f"{event.get('timestamp', '')}",
        f"{bus}",
        f"{direction.upper()}",
        f"{command}",
        f"status={status}",
        f"seq={seq}",
        f"len={payload_len}",
    ]
    if latency is not None:
        parts.append(f"lat={float(latency):.2f}ms")
    if error:
        parts.append(f"error={error}")
    if raw and event.get("raw_hex"):
        parts.append(f"raw={event['raw_hex']}")
    return f"{prefix}{' | '.join(parts)}{reset}"


def _event_key(event: dict) -> tuple:
    return (
        event.get("timestamp"),
        event.get("bus"),
        event.get("direction"),
        event.get("sequence_number"),
        event.get("command"),
        event.get("status"),
        event.get("error"),
        event.get("raw_hex"),
    )


def _print_lines(lines: Iterable[str], *, bus: str, color: bool, raw: bool, error_only: bool) -> int:
    count = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            print(line)
            count += 1
            continue
        if bus != "ALL" and str(event.get("bus", "")).upper() != bus:
            continue
        if error_only and not (event.get("error") or event.get("direction") == "error"):
            continue
        print(_format_event(event, color=color, raw=raw))
        count += 1
    return count


def _parse_log_lines(lines: Iterable[str], *, bus: str, error_only: bool, limit: int) -> list[dict]:
    events: list[dict] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if bus != "ALL" and str(event.get("bus", "")).upper() != bus:
            continue
        if error_only and not (event.get("error") or event.get("direction") == "error"):
            continue
        events.append(event)
    return events[-max(1, limit) :]


def _read_new_lines(path: Path, offset: int) -> tuple[list[str], int]:
    if not path.exists():
        return [], offset
    with path.open("r", encoding="utf-8") as fp:
        fp.seek(offset)
        lines = fp.readlines()
        return lines, fp.tell()


def _iter_existing(paths: Dict[str, Path]) -> Iterable[str]:
    for path in paths.values():
        if not path.exists():
            continue
        yield from path.read_text(encoding="utf-8").splitlines()


def _read_key() -> Optional[str]:
    if os.name == "nt":
        try:
            import msvcrt

            if not msvcrt.kbhit():
                return None
            return msvcrt.getwch()
        except Exception:
            return None
    try:
        import select

        if select.select([sys.stdin], [], [], 0)[0]:
            return sys.stdin.read(1)
    except Exception:
        return None
    return None


def _clear_screen() -> None:
    os.system("cls" if os.name == "nt" else "clear")


def _print_header(*, mode: str, bus: str, paused: bool, raw: bool, error_only: bool, color: bool) -> None:
    prefix = COLORS["info"] if color else ""
    reset = COLORS["reset"] if color else ""
    state = "paused" if paused else "running"
    print(
        f"{prefix}[spi-monitor] {mode} | bus={bus} | {state} | raw={'on' if raw else 'off'} | "
        f"errors={'only' if error_only else 'all'}{reset}"
    )
    print("Keys: 0 SPI0 | 1 SPI1 | 2 SPI2 | a all | p pause | r raw | e errors | c clear view | l clear logs | q quit")


def _handle_key(
    key: Optional[str],
    *,
    bus: str,
    paused: bool,
    raw: bool,
    error_only: bool,
) -> tuple[str, bool, bool, bool, str]:
    if not key:
        return bus, paused, raw, error_only, ""
    key = key.lower()
    if key == "q":
        return bus, paused, raw, error_only, "quit"
    if key in {"0", "1", "2", "a"}:
        return _normalize_bus(key), paused, raw, error_only, "refresh"
    if key == "p":
        return bus, not paused, raw, error_only, "refresh"
    if key == "r":
        return bus, paused, not raw, error_only, "refresh"
    if key == "e":
        return bus, paused, raw, not error_only, "refresh"
    if key == "c":
        return bus, paused, raw, error_only, "clear_view"
    if key == "l":
        return bus, paused, raw, error_only, "clear_logs"
    return bus, paused, raw, error_only, ""


class NetworkSpiClient:
    def __init__(self, *, host: str, port: int, session: dict, timeout: float = 2.0) -> None:
        self.host = host
        self.port = port
        self.session = session
        self.timeout = timeout
        self._last_status: dict = {}

    def events(self, *, bus: str, limit: int, error_only: bool) -> list[dict]:
        response = send_control_command(
            self.host,
            self.port,
            "spi_traffic_events",
            session=self.session,
            timeout=self.timeout,
            bus=bus,
            limit=limit,
            error_only=error_only,
        )
        stm_status = response.get("stm")
        if isinstance(stm_status, dict):
            self._last_status = stm_status
        elif response.get("traffic"):
            self._last_status = {"traffic": response.get("traffic", {})}
        return response.get("events", [])

    def clear(self, *, clear_logs: bool = True) -> None:
        send_control_command(
            self.host,
            self.port,
            "spi_traffic_clear",
            session=self.session,
            timeout=self.timeout,
            clear_logs=clear_logs,
        )

    def status(self) -> dict:
        if self._last_status:
            return dict(self._last_status)
        response = send_control_command(
            self.host,
            self.port,
            "spi_traffic_status",
            session=self.session,
            timeout=self.timeout,
        )
        return response.get("stm", {})


class LocalFileSpiClient:
    def __init__(self, *, device_root: Path) -> None:
        self.device_root = device_root
        self.paths = _log_paths(device_root)

    def events(self, *, bus: str, limit: int, error_only: bool) -> list[dict]:
        return _parse_log_lines(_iter_existing(self.paths), bus=bus, error_only=error_only, limit=limit)

    def clear(self, *, clear_logs: bool = True) -> None:
        if not clear_logs:
            return
        for path in self.paths.values():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")

    def status(self) -> dict:
        counters = {bus: {"tx": 0, "rx": 0, "error": 0, "bytes": 0} for bus in LOG_FILES}
        last_event = None
        for event in _parse_log_lines(_iter_existing(self.paths), bus="ALL", error_only=False, limit=500):
            last_event = event
            bus = str(event.get("bus", ""))
            direction = str(event.get("direction", ""))
            if bus not in counters:
                counters[bus] = {"tx": 0, "rx": 0, "error": 0, "bytes": 0}
            if direction in {"tx", "rx"}:
                counters[bus][direction] += 1
                counters[bus]["bytes"] += int(event.get("packet_length") or event.get("payload_length") or 0)
            if event.get("error") or direction == "error":
                counters[bus]["error"] += 1
        return {
            "enabled": True,
            "simulation_mode": True,
            "traffic": {"counters": counters, "last_event": last_event, "last_error": ""},
        }


def _resolve_network_client(args) -> NetworkSpiClient:
    cfg = load_sysadmin_config()
    registry = args.registry or Path(cfg["paths"]["registry"])
    registry = _resolve(registry)
    host = args.host or cfg["network"]["default_host"]
    port = args.port or int(cfg["network"]["control_port"])
    if not args.device:
        raise SystemExit("--device is required in network mode.")
    resolved_host, resolved_port, device_id = resolve_endpoint(device=args.device, registry=registry, host=host, port=port)
    if not device_id:
        raise SystemExit("Device ID could not be resolved.")
    sessions_path = _resolve(args.sessions_file)
    session = get_session(device_id, sessions_path)
    if not session:
        raise SystemExit("No active session. Connect to the device in SysAdmin before starting the SPI monitor.")
    return NetworkSpiClient(host=resolved_host, port=resolved_port, session=session, timeout=args.timeout)


class SpiMonitorApp(App):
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
    #bus_list {
        height: 8;
        margin-bottom: 1;
    }
    #event_table {
        height: 1fr;
    }
    #status_box {
        height: 23;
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
        ("0", "select_bus('SPI0_CONTROL')", "SPI0"),
        ("1", "select_bus('SPI1_DATA')", "SPI1"),
        ("2", "select_bus('SPI2_SERVICE')", "SPI2"),
        ("a", "select_bus('ALL')", "All"),
        ("p", "toggle_pause", "Pause"),
        ("space", "toggle_pause", "Pause"),
        ("r", "toggle_raw", "Raw"),
        ("e", "toggle_errors", "Errors"),
        ("c", "clear_view", "Clear view"),
        ("l", "clear_logs", "Clear logs"),
    ]

    def __init__(self, *, client, mode_label: str, args) -> None:
        super().__init__()
        self.client = client
        self.mode_label = mode_label
        self.args = args
        self.bus = _normalize_bus(args.bus)
        self.raw = bool(args.raw)
        self.error_only = bool(args.error_only)
        self.paused = False
        self.seen: set[tuple] = set()
        self.last_error = ""

    def compose(self) -> ComposeResult:
        with Horizontal(id="top_bar"):
            self.title_widget = Static("SPI Monitor", id="title")
            self.mode_widget = Static("", id="mode")
            yield self.title_widget
            yield self.mode_widget
        with Horizontal(id="layout"):
            with Vertical(id="left"):
                yield Label("Bus", classes="section-title")
                self.bus_list = ListView(
                    ListItem(Label("A  All")),
                    ListItem(Label("0  SPI0_CONTROL")),
                    ListItem(Label("1  SPI1_DATA")),
                    ListItem(Label("2  SPI2_SERVICE")),
                    id="bus_list",
                )
                yield self.bus_list
                self.pause_button = Button("Pause", id="pause_button", classes="control-button")
                self.raw_button = Button("Raw off", id="raw_button", classes="control-button")
                self.error_button = Button("Errors all", id="error_button", classes="control-button")
                self.clear_view_button = Button("Clear view", id="clear_view_button", classes="control-button")
                self.clear_logs_button = Button("Clear device logs", id="clear_logs_button", classes="control-button")
                yield self.pause_button
                yield self.raw_button
                yield self.error_button
                yield self.clear_view_button
                yield self.clear_logs_button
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
        self.table.add_columns("Time", "Bus", "Dir", "Command", "Status", "Seq", "Len", "Latency/Error")
        self._sync_bus_list()
        self._update_header()
        self._update_controls()
        self.set_interval(max(float(self.args.interval), 0.1), self._poll)
        self._log_message("ready")
        self._poll()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view is self.bus_list:
            mapping = ["ALL", "SPI0_CONTROL", "SPI1_DATA", "SPI2_SERVICE"]
            index = self.bus_list.index
            if index is not None and 0 <= index < len(mapping):
                self.action_select_bus(mapping[index])

    def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""
        if button_id == "pause_button":
            self.action_toggle_pause()
        elif button_id == "raw_button":
            self.action_toggle_raw()
        elif button_id == "error_button":
            self.action_toggle_errors()
        elif button_id == "clear_view_button":
            self.action_clear_view()
        elif button_id == "clear_logs_button":
            self.action_clear_logs()

    def action_select_bus(self, bus: str) -> None:
        self.bus = _normalize_bus(bus)
        self.action_clear_view()
        self._sync_bus_list()
        self._update_header()
        self._log_message(f"bus={self.bus}")

    def action_toggle_pause(self) -> None:
        self.paused = not self.paused
        self._update_header()
        self._update_controls()
        self._log_message("paused" if self.paused else "resumed")

    def action_toggle_raw(self) -> None:
        self.raw = not self.raw
        self.action_clear_view()
        self._update_controls()
        self._log_message(f"raw={'on' if self.raw else 'off'}")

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
            self.table.add_columns("Time", "Bus", "Dir", "Command", "Status", "Seq", "Len", "Latency/Error")

    def action_clear_logs(self) -> None:
        try:
            self.client.clear(clear_logs=True)
            self.action_clear_view()
            self._log_message("device monitor logs cleared")
        except Exception as exc:
            self.last_error = str(exc)
            self._log_message(f"clear failed: {exc}", error=True)
        self._update_status()

    def _poll(self) -> None:
        if self.paused:
            self._update_status()
            return
        try:
            events = self.client.events(bus=self.bus, limit=int(self.args.limit), error_only=self.error_only)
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
        style = "cyan" if direction == "tx" else "green"
        if event.get("error") or direction == "error":
            style = "red"
        latency = event.get("latency_ms")
        tail = str(event.get("error") or "")
        if latency is not None:
            tail = f"{float(latency):.2f} ms"
        if self.raw and event.get("raw_hex"):
            tail = f"{tail} {event.get('raw_hex')}".strip()
        timestamp = str(event.get("timestamp", ""))
        time_label = timestamp[11:23] if len(timestamp) >= 23 else timestamp
        self.table.add_row(
            time_label,
            Text(str(event.get("bus", "")), style=style),
            Text(direction.upper(), style=style),
            str(event.get("command") or ""),
            str(event.get("status") or ""),
            str(event.get("sequence_number") or ""),
            str(event.get("payload_length") or 0),
            Text(tail, style=style if event.get("error") else ""),
        )

    def _update_status(self) -> None:
        try:
            status = self.client.status()
        except Exception as exc:
            self.last_error = str(exc)
            status = {}
        traffic = status.get("traffic") or {}
        counters = traffic.get("counters") or {}
        settings = traffic.get("settings") or {}
        health = traffic.get("health") or {}
        stm_status = status.get("last_status") or {}
        lines = [
            f"Mode: {self.mode_label}",
            f"Bus: {self.bus}",
            f"State: {'paused' if self.paused else 'running'}",
            f"Raw: {'on' if self.raw else 'off'}",
            f"Errors: {'only' if self.error_only else 'all'}",
            "",
        ]
        if stm_status:
            lines.extend(
                [
                    f"STM: {stm_status.get('state', 'n/a')}",
                    f"Log: {'on' if stm_status.get('logging_active') else 'off'}",
                    "",
                ]
            )
        selected_buses = SPI_BUSES if self.bus == "ALL" else (self.bus,)
        if self.bus != "ALL":
            bus = self.bus
            bus_settings = settings.get(bus, {})
            bus_health = health.get(bus, {})
            values = counters.get(bus, {})
            lines.extend(
                [
                    "Settings",
                    f"Device: {bus_settings.get('device', 'n/a')}",
                    f"Speed: {_format_hz(bus_settings.get('speed_hz'))}",
                    f"Mode: {bus_settings.get('mode', 'n/a')}  BPW: {bus_settings.get('bits_per_word', 'n/a')}",
                    f"Order: {bus_settings.get('bit_order', 'n/a')}  CS: {bus_settings.get('cs_polarity', 'n/a')}",
                    "",
                    "Health",
                    f"Load: {_format_pct(bus_health.get('bus_load_percent'))}",
                    f"Rate: {_format_rate(bus_health.get('data_rate_kbps'))}",
                    f"Error rate: {_format_pct(bus_health.get('error_rate_percent'))}",
                    f"Last activity: {_format_age(bus_health.get('last_event_age_s'))}",
                    f"Events: tx {values.get('tx', 0)} rx {values.get('rx', 0)} err {values.get('error', 0)}",
                    f"Bytes: {values.get('bytes', 0)}",
                ]
            )
            if bus_health.get("last_error"):
                lines.append(f"Bus error: {bus_health.get('last_error')}")
        else:
            lines.append("Bus Health")
            for bus in selected_buses:
                values = counters.get(bus, {})
                bus_settings = settings.get(bus, {})
                bus_health = health.get(bus, {})
                lines.append(
                    f"{_short_bus(bus)} {_format_hz(bus_settings.get('speed_hz'))} "
                    f"load {_format_pct(bus_health.get('bus_load_percent'))} "
                    f"rate {_format_rate(bus_health.get('data_rate_kbps'))} "
                    f"err {values.get('error', 0)}"
                )
            lines.extend(["", "Counters"])
            for bus in selected_buses:
                values = counters.get(bus, {})
                lines.append(
                    f"{_short_bus(bus)} tx {values.get('tx', 0)} rx {values.get('rx', 0)} bytes {values.get('bytes', 0)}"
                )
        if self.last_error:
            lines.extend(["", f"Last error: {self.last_error}"])
        self.status_box.update("\n".join(lines))

    def _update_header(self) -> None:
        self.mode_widget.update(f"{self.mode_label} | {self.bus} | {'paused' if self.paused else 'live'}")

    def _update_controls(self) -> None:
        self.pause_button.label = "Resume" if self.paused else "Pause"
        self.raw_button.label = "Raw on" if self.raw else "Raw off"
        self.error_button.label = "Errors only" if self.error_only else "Errors all"

    def _sync_bus_list(self) -> None:
        index = {"ALL": 0, "SPI0_CONTROL": 1, "SPI1_DATA": 2, "SPI2_SERVICE": 3}.get(self.bus, 0)
        try:
            self.bus_list.index = index
        except Exception:
            pass

    def _log_message(self, message: str, *, error: bool = False) -> None:
        style = "red" if error else "blue"
        self.message_log.write(Text(message, style=style))


def _run_network_monitor(args) -> None:
    client = _resolve_network_client(args)
    bus = _normalize_bus(args.bus)
    raw = bool(args.raw)
    error_only = bool(args.error_only)
    color = not args.no_color
    if args.once:
        events = client.events(bus=bus, limit=args.limit, error_only=error_only)
        for event in events:
            print(_format_event(event, color=color, raw=raw))
        if not events:
            print("No SPI traffic events available.")
        return

    seen: set[tuple] = set()
    paused = False
    _clear_screen()
    _print_header(mode="network", bus=bus, paused=paused, raw=raw, error_only=error_only, color=color)
    try:
        while True:
            key = _read_key()
            bus, paused, raw, error_only, command = _handle_key(key, bus=bus, paused=paused, raw=raw, error_only=error_only)
            if command == "quit":
                return
            if command == "clear_view":
                seen.clear()
                _clear_screen()
                _print_header(mode="network", bus=bus, paused=paused, raw=raw, error_only=error_only, color=color)
            elif command == "clear_logs":
                client.clear(clear_logs=True)
                seen.clear()
                _clear_screen()
                _print_header(mode="network", bus=bus, paused=paused, raw=raw, error_only=error_only, color=color)
                print("[spi-monitor] device SPI monitor logs cleared")
            elif command == "refresh":
                _clear_screen()
                _print_header(mode="network", bus=bus, paused=paused, raw=raw, error_only=error_only, color=color)
            if not paused:
                try:
                    events = client.events(bus=bus, limit=args.limit, error_only=error_only)
                except (OSError, socket.error, RuntimeError) as exc:
                    print(f"{COLORS['warn'] if color else ''}[warn] {exc}{COLORS['reset'] if color else ''}")
                    events = []
                for event in events:
                    key = _event_key(event)
                    if key in seen:
                        continue
                    seen.add(key)
                    print(_format_event(event, color=color, raw=raw))
            time.sleep(max(args.interval, 0.05))
    except KeyboardInterrupt:
        pass


def _run_network_textual_monitor(args) -> None:
    client = _resolve_network_client(args)
    SpiMonitorApp(client=client, mode_label="network", args=args).run()


def _run_local_file_monitor(args) -> None:
    device_root = _resolve(args.device_root)
    paths = _log_paths(device_root)
    bus = _normalize_bus(args.bus)
    raw = bool(args.raw)
    error_only = bool(args.error_only)
    color = not args.no_color
    if args.once:
        printed = _print_lines(_iter_existing(paths), bus=bus, color=color, raw=raw, error_only=error_only)
        if printed == 0:
            print(f"No SPI traffic logs found under {device_root / 'state' / 'system_logs'}")
        return

    paused = False
    offsets = {bus_name: (path.stat().st_size if path.exists() else 0) for bus_name, path in paths.items()}
    _clear_screen()
    _print_header(mode="local-files", bus=bus, paused=paused, raw=raw, error_only=error_only, color=color)
    try:
        while True:
            key = _read_key()
            bus, paused, raw, error_only, command = _handle_key(key, bus=bus, paused=paused, raw=raw, error_only=error_only)
            if command == "quit":
                return
            if command in {"clear_view", "refresh"}:
                _clear_screen()
                _print_header(mode="local-files", bus=bus, paused=paused, raw=raw, error_only=error_only, color=color)
            elif command == "clear_logs":
                for path in paths.values():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("", encoding="utf-8")
                offsets = {bus_name: 0 for bus_name in paths}
                _clear_screen()
                _print_header(mode="local-files", bus=bus, paused=paused, raw=raw, error_only=error_only, color=color)
                print("[spi-monitor] local SPI logs cleared")
            if not paused:
                for bus_name, path in paths.items():
                    lines, offsets[bus_name] = _read_new_lines(path, offsets.get(bus_name, 0))
                    _print_lines(lines, bus=bus, color=color, raw=raw, error_only=error_only)
            time.sleep(max(args.interval, 0.05))
    except KeyboardInterrupt:
        pass


def _run_local_file_textual_monitor(args) -> None:
    device_root = _resolve(args.device_root)
    client = LocalFileSpiClient(device_root=device_root)
    SpiMonitorApp(client=client, mode_label="local-files", args=args).run()


def main() -> None:
    parser = argparse.ArgumentParser(description="Monitor simulated STM SPI traffic.")
    parser.add_argument("--device", help="Device alias/ID from FindSys registry. Required for network mode.")
    parser.add_argument("--registry", type=Path)
    parser.add_argument("--sessions-file", type=Path, default=DEFAULT_SESSIONS_FILE)
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--timeout", type=float, default=2.0)
    parser.add_argument("--device-root", type=Path, default=DEFAULT_DEVICE_ROOT, help="Device root for --local-files debug mode.")
    parser.add_argument("--local-files", action="store_true", help="Read device log files directly. Debug-only shortcut.")
    parser.add_argument("--bus", default="ALL", help="ALL, 0/SPI0, 1/SPI1, 2/SPI2.")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--once", action="store_true", help="Print current events once and exit.")
    parser.add_argument("--raw", action="store_true", help="Include raw frame hex.")
    parser.add_argument("--error-only", action="store_true", help="Show only errors.")
    parser.add_argument("--no-color", action="store_true", help="Disable ANSI colors.")
    parser.add_argument("--interval", type=float, default=0.25)
    args = parser.parse_args()

    args.bus = _normalize_bus(args.bus)
    if args.once and args.local_files:
        _run_local_file_monitor(args)
    elif args.once:
        _run_network_monitor(args)
    elif args.local_files:
        _run_local_file_textual_monitor(args)
    else:
        _run_network_textual_monitor(args)


if __name__ == "__main__":
    main()
