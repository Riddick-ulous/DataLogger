from __future__ import annotations

import argparse
import queue
import sys
import json
import time
import socket
import threading
from pathlib import Path
from typing import Dict, List, Optional
from collections import deque
from copy import deepcopy
from datetime import datetime, timezone

try:  # pragma: no cover - PySide6 might be missing on CI
    from PySide6 import QtCore, QtWidgets
except ImportError:  # pragma: no cover - graceful fallback
    QtCore = QtWidgets = None

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.append(str(REPO_ROOT))
SYSADMIN_SCRIPTS = REPO_ROOT / "sysadmin" / "scripts"
if str(SYSADMIN_SCRIPTS) not in sys.path:
    sys.path.append(str(SYSADMIN_SCRIPTS))

from config_loader import load_sysadmin_config  # type: ignore
from sysadmin.live.dummy_stream import DummyStreamSource, load_dynamic_table_entries  # type: ignore
from sysadmin.live.layout_runtime import LayoutManager  # type: ignore
from findsys_helpers import load_registry_entries, start_session_watchdog  # type: ignore
from session_state import DEFAULT_SESSIONS_FILE, get_session  # type: ignore
from sysadmin.debug_log import log_event, capture_registry_entry, capture_connections_state  # type: ignore
from device_control import send_control_command  # type: ignore
from sysadmin.core.channel_catalog import Channel, load_channel_catalog  # type: ignore
from sysadmin.core.live_layout import (  # type: ignore
    LiveLayout,
    LayoutWidget,
    add_widget as add_layout_widget,
    load_layout as load_project_live_layout,
    move_widget,
    remove_widget,
    save_layout as save_project_live_layout,
    update_widget_properties,
    update_widget_type,
    validate_layout as validate_project_live_layout,
)


def build_debug_snapshots(context: Optional[dict]) -> dict:
    if not context:
        return {}
    snapshots: dict = {}
    registry_entry = capture_registry_entry(context.get("registry"), context.get("device_alias"))
    if registry_entry:
        snapshots["registry_snapshot"] = registry_entry
    connections = capture_connections_state(context.get("device_root"))
    if connections:
        snapshots["connections_snapshot"] = connections
    return snapshots


class StreamStats:
    def __init__(self, path: Path, interval: float = 1.0, *, meta: Optional[dict] = None):
        self.path = path if path.is_absolute() else Path.cwd() / path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.interval = max(0.5, interval)
        self.lock = threading.Lock()
        self.last_write = 0.0
        self.data = {
            "frames_received": 0,
            "values_received": 0,
            "bytes_received": 0,
            "last_frame_ts": "",
            "last_receive_ts": "",
            "last_error": "",
            "updated": "",
        }
        if meta:
            self.data.update(meta)

    def record_line(self, line_len: int, frame: dict) -> None:
        with self.lock:
            self.data["frames_received"] += 1
            self.data["bytes_received"] += int(line_len)
            if isinstance(frame, dict) and "values" in frame:
                self.data["values_received"] += len(frame.get("values", []))
                self.data["last_frame_ts"] = frame.get("timestamp", "") or ""
            self.data["last_receive_ts"] = datetime.now(timezone.utc).isoformat()
            self.data["updated"] = self.data["last_receive_ts"]

    def record_error(self, message: str) -> None:
        with self.lock:
            self.data["last_error"] = message
            self.data["updated"] = datetime.now(timezone.utc).isoformat()

    def write(self, *, force: bool = False) -> None:
        now = time.monotonic()
        if not force and (now - self.last_write) < self.interval:
            return
        with self.lock:
            payload = dict(self.data)
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.last_write = now


class HeartbeatThread(threading.Thread):
    def __init__(
        self,
        host: str,
        port: int,
        slot: int,
        session_token: str,
        interval: float,
        *,
        debug_context: Optional[dict] = None,
    ):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
        self.slot = slot
        self.session_token = session_token
        self.interval = max(0.5, interval)
        self.debug_context = debug_context or {}
        self._stop_event = threading.Event()
        self._last_error = ""

    def stop(self) -> None:
        self._stop_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                send_control_command(
                    self.host,
                    self.port,
                    "heartbeat",
                    session={"slot": self.slot, "session_token": self.session_token},
                    timeout=2.0,
                    client_ts=datetime.now(timezone.utc).isoformat(),
                    client_source="live_gui",
                )
                self._last_error = ""
            except Exception as exc:
                message = str(exc)
                if message != self._last_error:
                    snapshot = build_debug_snapshots(self.debug_context)
                    log_event(
                        "live_gui_heartbeat_failed",
                        host=self.host,
                        port=self.port,
                        slot=self.slot,
                        message=message,
                        **snapshot,
                    )
                    self._last_error = message
            self._stop_event.wait(self.interval)


class NetworkStreamSource(threading.Thread):
    def __init__(
        self,
        host: str,
        port: int,
        control_port: Optional[int],
        slot: int,
        session_token: str,
        queue_obj: queue.Queue,
        *,
        debug_context: Optional[dict] = None,
        stats: Optional[StreamStats] = None,
    ):
        super().__init__(daemon=True)
        self.host = host
        self.port = port
        self.control_port = int(control_port) if control_port is not None else None
        self.slot = slot
        self.session_token = session_token
        self.queue = queue_obj
        self._stop_event = threading.Event()
        self._socket = None
        self.debug_context = debug_context or {}
        self.stats = stats

    def stop(self) -> None:
        self._stop_event.set()
        if self._socket:
            try:
                self._socket.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                self._socket.close()
            except OSError:
                pass

    def run(self) -> None:
        try:
            with socket.create_connection((self.host, self.port), timeout=5) as sock:
                self._socket = sock
                fp = sock.makefile("rb")
                handshake = {"slot": self.slot, "session_token": self.session_token}
                sock.sendall(json.dumps(handshake).encode("utf-8") + b"\n")
                ack_line = fp.readline()
                if not ack_line:
                    self.queue.put({"type": "error", "message": "live stream handshake failed"})
                    return
                try:
                    ack = json.loads(ack_line.decode("utf-8"))
                except json.JSONDecodeError:
                    self.queue.put({"type": "error", "message": "invalid handshake response"})
                    return
                if ack.get("status") != "ok":
                    message = ack.get("message", "subscription rejected")
                    log_event("live_stream_rejected", host=self.host, port=self.port, slot=self.slot, message=message)
                    if self.stats:
                        self.stats.record_error(message)
                    self.queue.put({"type": "error", "message": message})
                    return
                info_msg = ack.get("message", "live stream connected")
                snapshot = build_debug_snapshots(self.debug_context)
                log_event("live_stream_connected", host=self.host, port=self.port, slot=self.slot, message=info_msg, **snapshot)
                self.queue.put({"type": "info", "message": info_msg})
                while not self._stop_event.is_set():
                    line = fp.readline()
                    if not line:
                        break
                    try:
                        frame = json.loads(line.decode("utf-8"))
                    except json.JSONDecodeError:
                        continue
                    if self.stats:
                        self.stats.record_line(len(line), frame)
                        self.stats.write()
                    if "values" in frame:
                        self.queue.put(frame)
            if not self._stop_event.is_set():
                snapshot = build_debug_snapshots(self.debug_context)
                log_event("live_stream_closed", host=self.host, port=self.port, slot=self.slot, **snapshot)
                if self.stats:
                    self.stats.record_error("stream closed")
                    self.stats.write(force=True)
                self.queue.put({"type": "closed", "message": "live stream closed by device"})
        except Exception as exc:
            snapshot = build_debug_snapshots(self.debug_context)
            log_event("live_stream_error", host=self.host, port=self.port, slot=self.slot, message=str(exc), **snapshot)
            if self.stats:
                self.stats.record_error(str(exc))
                self.stats.write(force=True)
            self.queue.put({"type": "error", "message": str(exc)})


class GridTracker:
    """Helper that assigns grid positions when pages omit explicit coordinates."""

    def __init__(self, columns: int = 2):
        self.columns = max(1, columns)
        self.count = 0

    def allocate(self, position: Optional[Dict]) -> tuple[int, int, int, int]:
        if position and ("row" in position or "column" in position):
            row = int(position.get("row", 0))
            column = int(position.get("column", 0))
        else:
            row = self.count // self.columns
            column = self.count % self.columns
            self.count += 1
        row_span = int(position.get("row_span", position.get("rows", 1))) if position else 1
        column_span = int(position.get("col_span", position.get("cols", 1))) if position else 1
        return row, column, max(1, row_span), max(1, column_span)


def _merge_config(template_defaults: Optional[dict], widget_config: dict) -> dict:
    merged = deepcopy(template_defaults) if template_defaults else {}
    for key, value in widget_config.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_config(merged.get(key, {}), value)
        else:
            merged[key] = value
    return merged


if QtWidgets is not None:

    class LiveWidget(QtWidgets.QWidget):  # type: ignore[misc]
        def update_value(self, value: float, frame: Optional[dict] = None) -> None:  # pragma: no cover - UI only
            pass


    class NumericWidget(LiveWidget):
        def __init__(self, *, label: str, unit: str, decimals: int, compact: bool):
            super().__init__()
            layout = QtWidgets.QVBoxLayout() if not compact else QtWidgets.QHBoxLayout()
            layout.setContentsMargins(6, 6, 6, 6)
            self.setLayout(layout)
            self.label = QtWidgets.QLabel(label or "Value")
            self.label.setStyleSheet("font-weight: bold")
            self.value_label = QtWidgets.QLabel("--")
            font = self.value_label.font()
            font.setPointSize(18 if not compact else 12)
            font.setBold(True)
            self.value_label.setFont(font)
            layout.addWidget(self.label)
            layout.addWidget(self.value_label)
            if compact:
                layout.addStretch()
            self.decimals = max(0, decimals)
            self.unit = unit

        def update_value(self, value: float, frame: Optional[dict] = None) -> None:
            text = f"{value:.{self.decimals}f}"
            if self.unit:
                text = f"{text} {self.unit}"
            self.value_label.setText(text)


    class StatusLampWidget(LiveWidget):
        def __init__(self, *, label: str, true_label: str, false_label: str, true_color: str, false_color: str):
            super().__init__()
            layout = QtWidgets.QHBoxLayout()
            layout.setContentsMargins(6, 6, 6, 6)
            self.setLayout(layout)
            self.indicator = QtWidgets.QLabel("")
            self.indicator.setFixedSize(20, 20)
            self.indicator.setStyleSheet("border-radius: 10px; background: #bdc3c7;")
            layout.addWidget(self.indicator)
            self.text = QtWidgets.QLabel(label or "Status")
            layout.addWidget(self.text)
            layout.addStretch()
            self.true_label = true_label or "Active"
            self.false_label = false_label or "Idle"
            self.true_color = true_color or "#2ecc71"
            self.false_color = false_color or "#bdc3c7"

        def update_value(self, value: float, frame: Optional[dict] = None) -> None:
            is_active = bool(value)
            color = self.true_color if is_active else self.false_color
            state = self.true_label if is_active else self.false_label
            self.indicator.setStyleSheet(f"border-radius: 10px; background: {color};")
            self.text.setText(state)


    class PanelWidget(QtWidgets.QGroupBox):  # type: ignore[misc]
        def __init__(self, title: str, *, columns: int = 2):
            super().__init__(title or "")
            self.inner_layout = QtWidgets.QGridLayout()
            self.setLayout(self.inner_layout)
            self.tracker = GridTracker(columns=columns)

        def add_child(self, widget: QtWidgets.QWidget, position: Optional[Dict] = None) -> None:
            row, col, row_span, col_span = self.tracker.allocate(position)
            self.inner_layout.addWidget(widget, row, col, row_span, col_span)


    class DashboardWidget(QtWidgets.QWidget):  # type: ignore[misc]
        def __init__(self, manager: LayoutManager, page_id: Optional[str], param_routes: Dict[str, List[LiveWidget]]):
            super().__init__()
            self.manager = manager
            self.page = manager.get_page(page_id)
            self.param_routes = param_routes
            layout = QtWidgets.QGridLayout()
            layout.setContentsMargins(10, 10, 10, 10)
            self.setLayout(layout)
            tracker = GridTracker(columns=2)
            for widget in self.page.widgets:
                self._add_widget(widget, layout, tracker)

        def _add_widget(self, widget_spec, target_layout, tracker: GridTracker) -> None:
            component = self._build_component(widget_spec)
            row, col, row_span, col_span = tracker.allocate(widget_spec.position)
            target_layout.addWidget(component, row, col, row_span, col_span)

        def _build_component(self, widget_spec) -> QtWidgets.QWidget:
            template_defaults = widget_spec.template_ref.defaults if widget_spec.template_ref else {}
            config = _merge_config(template_defaults, widget_spec.config)
            widget_type = widget_spec.template_ref.widget_type if widget_spec.template_ref else widget_spec.template
            if widget_type == "numeric":
                display = config.get("display", {})
                widget = NumericWidget(
                    label=display.get("label", widget_spec.widget_id),
                    unit=display.get("unit", ""),
                    decimals=int(display.get("decimals", 1)),
                    compact=bool(display.get("compact", False)),
                )
            elif widget_type == "status":
                display = config.get("display", {})
                style = config.get("style", {})
                widget = StatusLampWidget(
                    label=display.get("label", widget_spec.widget_id),
                    true_label=display.get("true_label", "Active"),
                    false_label=display.get("false_label", "Idle"),
                    true_color=style.get("true_color", "#2ecc71"),
                    false_color=style.get("false_color", "#bdc3c7"),
                )
            elif widget_type == "container":
                display = config.get("display", {})
                layout_cfg = config.get("layout", {})
                widget = PanelWidget(display.get("title", widget_spec.widget_id), columns=int(layout_cfg.get("columns", 2)))
                for child in widget_spec.children:
                    child_component = self._build_component(child)
                    widget.add_child(child_component, child.position)
            else:
                widget = QtWidgets.QLabel(f"[{widget_spec.widget_id}]")
                widget.setToolTip(f"Template '{widget_type}' not yet implemented.")
            if widget_spec.binding:
                binding = self.manager.layout.resolve_binding(widget_spec.binding, self.page.page_id)
                if binding and isinstance(widget, LiveWidget):
                    self.param_routes.setdefault(binding.parameter, []).append(widget)
                    widget.setToolTip(f"{binding.parameter} @ {binding.stream}")
            return widget


    class ProjectValueWidget(LiveWidget):
        def __init__(self, widget: LayoutWidget, channel: Channel):
            super().__init__()
            self.widget_spec = widget
            self.channel = channel
            self.samples = deque(maxlen=120)
            self.setStyleSheet("ProjectValueWidget { border: 1px solid #444; }")
            layout = QtWidgets.QVBoxLayout()
            layout.setContentsMargins(6, 6, 6, 6)
            self.setLayout(layout)
            title = widget.title or channel.display_name or channel.channel_id
            self.title_label = QtWidgets.QLabel(title)
            self.title_label.setStyleSheet("font-weight: bold")
            self.value_label = QtWidgets.QLabel("--")
            font = self.value_label.font()
            font.setPointSize(14)
            font.setBold(True)
            self.value_label.setFont(font)
            self.quality_label = QtWidgets.QLabel("quality --")
            self.quality_label.setStyleSheet("color: #888")
            self.progress = None
            layout.addWidget(self.title_label)
            if widget.widget_type == "gauge":
                self.progress = QtWidgets.QProgressBar()
                self.progress.setRange(int(channel.minimum or 0), int(channel.maximum or 100))
                layout.addWidget(self.progress)
            layout.addWidget(self.value_label)
            layout.addWidget(self.quality_label)

        def update_value(self, value: float, frame: Optional[dict] = None) -> None:
            self.samples.append(value)
            unit = self.widget_spec.unit or self.channel.unit
            quality = "valid"
            age = ""
            source = self.channel.source
            if frame:
                quality = str(frame.get("quality", "valid"))
                source = str(frame.get("source", source))
                if frame.get("age_ms") is not None:
                    age = f" age {frame.get('age_ms')}ms"
            if self.widget_spec.widget_type == "graph":
                text = f"{value:.2f} {unit}".strip()
                self.value_label.setText(f"{text} ({len(self.samples)} samples)")
            elif self.widget_spec.widget_type == "table":
                self.value_label.setText(f"{self.channel.parameter}: {value:.2f} {unit}".strip())
            else:
                self.value_label.setText(f"{value:.2f} {unit}".strip())
            if self.progress is not None:
                self.progress.setValue(int(value))
            self.quality_label.setText(f"{source} | {quality}{age}")


    class ProjectControlWidget(QtWidgets.QGroupBox):  # type: ignore[misc]
        def __init__(self, widget: LayoutWidget, channel: Channel, send_callback):
            super().__init__(widget.title or channel.display_name or channel.channel_id)
            self.channel = channel
            self.send_callback = send_callback
            layout = QtWidgets.QVBoxLayout()
            self.setLayout(layout)
            self.input = None
            if channel.choices:
                combo = QtWidgets.QComboBox()
                for raw, label in channel.choices.items():
                    combo.addItem(f"{raw}: {label}", raw)
                self.input = combo
            else:
                edit = QtWidgets.QLineEdit()
                edit.setPlaceholderText("value")
                self.input = edit
            self.status = QtWidgets.QLabel("ready")
            button = QtWidgets.QPushButton("Send")
            button.clicked.connect(self._send)
            layout.addWidget(QtWidgets.QLabel(f"{channel.network}/{channel.message}/{channel.signal}"))
            layout.addWidget(self.input)
            layout.addWidget(button)
            layout.addWidget(self.status)

        def _send(self) -> None:
            try:
                if isinstance(self.input, QtWidgets.QComboBox):
                    value = self.input.currentData()
                else:
                    value = self.input.text()
                result = self.send_callback(self.channel, value)
                self.status.setText(f"accepted: {result.get('status', 'ok')}")
            except Exception as exc:
                self.status.setText(f"rejected: {exc}")


    class DashboardWindow(QtWidgets.QMainWindow):  # type: ignore[misc]
        def __init__(
            self,
            manager: LayoutManager,
            page_id: Optional[str],
            *,
            entries: List[dict],
            table_path: Optional[Path],
            source_text: str = "Source: unknown",
            stream_source=None,
            queue_obj: Optional[queue.Queue] = None,
            debug_context: Optional[dict] = None,
            heartbeat_thread: Optional[HeartbeatThread] = None,
            project_root: Optional[Path] = None,
        ):
            super().__init__()
            self.manager = manager
            self.queue: queue.Queue = queue_obj or queue.Queue()
            self.param_routes: Dict[str, List[LiveWidget]] = {}
            self.dashboard = DashboardWidget(manager, page_id, self.param_routes)
            self.setCentralWidget(self.dashboard)
            self.setWindowTitle(f"{manager.layout.title} - {manager.current_page_id or 'page'}")
            self.status = QtWidgets.QStatusBar()
            self.setStatusBar(self.status)
            self.source_label = QtWidgets.QLabel(source_text)
            self.status.addPermanentWidget(self.source_label)
            self.diag_label = QtWidgets.QLabel("stream idle")
            self.status.addPermanentWidget(self.diag_label)
            self._frame_intervals = deque(maxlen=120)
            self._last_frame_time: Optional[float] = None
            self._last_diag_update = time.monotonic()
            self._status_note = ""
            self._note_expiry = 0.0
            self._diag_last_text = ""
            self._diag_last_logged = 0.0
            self.debug_context = debug_context or {}
            self.project_root = project_root
            self.project_channel_catalog = None
            self.project_channel_map: Dict[str, Channel] = {}
            self.project_live_layout: Optional[LiveLayout] = None
            self.channel_search = None
            self.channel_category = None
            self.channel_filter_can = None
            self.channel_filter_rx = None
            self.channel_filter_tx = None
            self.channel_filter_writable = None
            self.channel_list = None
            self.channel_details = None
            self.layout_widget_list = None
            self.widget_type_combo = None
            self.widget_title_edit = None
            self.widget_unit_edit = None
            self.widget_x_spin = None
            self.widget_y_spin = None
            self.widget_w_spin = None
            self.widget_h_spin = None
            self.layout_validation_label = None
            self.project_preview_container = None
            self.project_preview_layout = None
            self.project_route_widgets: Dict[str, List[LiveWidget]] = {}
            if table_path:
                self.status.showMessage(f"Dynamic table: {table_path}")
            if self.project_root:
                self._setup_project_editor()
            self.timer = QtCore.QTimer()
            self.timer.timeout.connect(self._pump_queue)
            self.timer.start(100)
            self.stream_source = stream_source
            self.heartbeat_thread = heartbeat_thread
            if self.stream_source:
                self.stream_source.start()
            if self.heartbeat_thread:
                self.heartbeat_thread.start()

        def _setup_project_editor(self) -> None:
            assert self.project_root is not None
            self.project_channel_catalog = load_channel_catalog(self.project_root)
            self.project_channel_map = self.project_channel_catalog.by_id()
            self.project_live_layout = load_project_live_layout(self.project_root)
            self.param_routes.clear()
            self._create_channel_dock()
            self._create_layout_dock()
            self._create_layout_center()
            self._refresh_channel_list()
            self._refresh_layout_widgets()
            self._refresh_project_preview()
            validation = validate_project_live_layout(self.project_live_layout, self.project_channel_catalog)
            if validation["warnings"]:
                self.status.showMessage(validation["warnings"][0])

        def _create_channel_dock(self) -> None:
            dock = QtWidgets.QDockWidget("Channels", self)
            panel = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout()
            panel.setLayout(layout)
            self.channel_search = QtWidgets.QLineEdit()
            self.channel_search.setPlaceholderText("Search channels")
            self.channel_search.textChanged.connect(self._refresh_channel_list)
            self.channel_category = QtWidgets.QComboBox()
            self.channel_category.addItem("All categories", "")
            categories = sorted({channel.category for channel in self.project_channel_map.values()})
            for category in categories:
                self.channel_category.addItem(category, category)
            self.channel_category.currentIndexChanged.connect(self._refresh_channel_list)
            filter_row = QtWidgets.QHBoxLayout()
            self.channel_filter_can = QtWidgets.QCheckBox("CAN")
            self.channel_filter_rx = QtWidgets.QCheckBox("RX")
            self.channel_filter_tx = QtWidgets.QCheckBox("TX")
            self.channel_filter_writable = QtWidgets.QCheckBox("Writable")
            for checkbox in (self.channel_filter_can, self.channel_filter_rx, self.channel_filter_tx, self.channel_filter_writable):
                checkbox.stateChanged.connect(self._refresh_channel_list)
                filter_row.addWidget(checkbox)
            self.channel_list = QtWidgets.QListWidget()
            self.channel_list.itemSelectionChanged.connect(self._show_selected_channel_details)
            self.channel_details = QtWidgets.QLabel("Select a channel")
            self.channel_details.setWordWrap(True)
            add_default = QtWidgets.QPushButton("Add to layout")
            add_numeric = QtWidgets.QPushButton("Add numeric")
            add_graph = QtWidgets.QPushButton("Add graph")
            add_control = QtWidgets.QPushButton("Add control")
            add_default.clicked.connect(lambda: self._add_selected_channel(None))
            add_numeric.clicked.connect(lambda: self._add_selected_channel("numeric"))
            add_graph.clicked.connect(lambda: self._add_selected_channel("graph"))
            add_control.clicked.connect(lambda: self._add_selected_channel("control"))
            layout.addWidget(self.channel_search)
            layout.addWidget(self.channel_category)
            layout.addLayout(filter_row)
            layout.addWidget(self.channel_list)
            layout.addWidget(self.channel_details)
            layout.addWidget(add_default)
            layout.addWidget(add_numeric)
            layout.addWidget(add_graph)
            layout.addWidget(add_control)
            dock.setWidget(panel)
            self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, dock)

        def _create_layout_dock(self) -> None:
            dock = QtWidgets.QDockWidget("Live Layout", self)
            panel = QtWidgets.QWidget()
            layout = QtWidgets.QVBoxLayout()
            panel.setLayout(layout)
            self.layout_widget_list = QtWidgets.QListWidget()
            self.layout_widget_list.itemSelectionChanged.connect(self._load_selected_widget_properties)
            self.widget_type_combo = QtWidgets.QComboBox()
            for widget_type in ("numeric", "gauge", "graph", "table", "control"):
                self.widget_type_combo.addItem(widget_type)
            self.widget_title_edit = QtWidgets.QLineEdit()
            self.widget_unit_edit = QtWidgets.QLineEdit()
            self.widget_x_spin = QtWidgets.QSpinBox()
            self.widget_y_spin = QtWidgets.QSpinBox()
            self.widget_w_spin = QtWidgets.QSpinBox()
            self.widget_h_spin = QtWidgets.QSpinBox()
            for spin in (self.widget_x_spin, self.widget_y_spin):
                spin.setRange(0, 99)
            for spin in (self.widget_w_spin, self.widget_h_spin):
                spin.setRange(1, 99)
            form = QtWidgets.QFormLayout()
            form.addRow("Type", self.widget_type_combo)
            form.addRow("Title", self.widget_title_edit)
            form.addRow("Unit", self.widget_unit_edit)
            form.addRow("x", self.widget_x_spin)
            form.addRow("y", self.widget_y_spin)
            form.addRow("w", self.widget_w_spin)
            form.addRow("h", self.widget_h_spin)
            apply_button = QtWidgets.QPushButton("Apply properties")
            remove_button = QtWidgets.QPushButton("Remove widget")
            save_button = QtWidgets.QPushButton("Save layout")
            apply_button.clicked.connect(self._apply_widget_properties)
            remove_button.clicked.connect(self._remove_selected_widget)
            save_button.clicked.connect(self._save_project_layout)
            self.layout_validation_label = QtWidgets.QLabel("")
            self.layout_validation_label.setWordWrap(True)
            layout.addWidget(self.layout_widget_list)
            layout.addLayout(form)
            layout.addWidget(apply_button)
            layout.addWidget(remove_button)
            layout.addWidget(save_button)
            layout.addWidget(self.layout_validation_label)
            dock.setWidget(panel)
            self.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)

        def _create_layout_center(self) -> None:
            scroll = QtWidgets.QScrollArea()
            scroll.setWidgetResizable(True)
            self.project_preview_container = QtWidgets.QWidget()
            self.project_preview_layout = QtWidgets.QGridLayout()
            self.project_preview_layout.setContentsMargins(12, 12, 12, 12)
            self.project_preview_layout.setSpacing(8)
            self.project_preview_container.setLayout(self.project_preview_layout)
            scroll.setWidget(self.project_preview_container)
            self.setCentralWidget(scroll)
            self.setWindowTitle(f"{self.manager.layout.title} - Live Layout Editor")

        def _refresh_channel_list(self) -> None:
            if self.channel_list is None or self.project_channel_catalog is None:
                return
            selected = self._selected_channel_id()
            self.channel_list.clear()
            search = self.channel_search.text() if self.channel_search else ""
            category = self.channel_category.currentData() if self.channel_category else ""
            channels = self.project_channel_catalog.filter(search=search or None, category=category or None)
            if self.channel_filter_can and self.channel_filter_can.isChecked():
                channels = [channel for channel in channels if "can" in channel.category.lower()]
            if self.channel_filter_rx and self.channel_filter_rx.isChecked():
                channels = [channel for channel in channels if channel.rx_observable]
            if self.channel_filter_tx and self.channel_filter_tx.isChecked():
                channels = [channel for channel in channels if channel.tx_capable]
            if self.channel_filter_writable and self.channel_filter_writable.isChecked():
                channels = [channel for channel in channels if channel.writable]
            for channel in channels:
                flags = []
                if channel.readable:
                    flags.append("R")
                if channel.writable:
                    flags.append("W")
                text = f"{channel.display_name} [{''.join(flags) or '-'}] - {channel.category}"
                item = QtWidgets.QListWidgetItem(text)
                item.setData(QtCore.Qt.UserRole, channel.channel_id)
                item.setToolTip(channel.channel_id)
                self.channel_list.addItem(item)
                if selected and channel.channel_id == selected:
                    item.setSelected(True)
            self._show_selected_channel_details()

        def _selected_channel_id(self) -> Optional[str]:
            if self.channel_list is None:
                return None
            items = self.channel_list.selectedItems()
            if not items:
                return None
            return str(items[0].data(QtCore.Qt.UserRole))

        def _selected_layout_widget_id(self) -> Optional[str]:
            if self.layout_widget_list is None:
                return None
            items = self.layout_widget_list.selectedItems()
            if not items:
                return None
            return str(items[0].data(QtCore.Qt.UserRole))

        def _show_selected_channel_details(self) -> None:
            if self.channel_details is None:
                return
            channel_id = self._selected_channel_id()
            channel = self.project_channel_map.get(channel_id or "")
            if channel is None:
                self.channel_details.setText("Select a channel")
                return
            warnings = "\n".join(f"warning: {item}" for item in channel.warnings)
            self.channel_details.setText(
                "\n".join(
                    [
                        channel.channel_id,
                        f"source: {channel.source}",
                        f"parameter: {channel.parameter or '-'}",
                        f"unit: {channel.unit or '-'}",
                        f"readable: {channel.readable} writable: {channel.writable}",
                        f"quality: {channel.quality_supported}",
                        warnings,
                    ]
                ).strip()
            )

        def _add_selected_channel(self, forced_type: Optional[str]) -> None:
            if self.project_live_layout is None:
                return
            channel_id = self._selected_channel_id()
            channel = self.project_channel_map.get(channel_id or "")
            if channel is None:
                self.status.showMessage("Select a channel first")
                return
            widget_type = forced_type or channel.default_widget_type
            if widget_type == "control" and not channel.writable:
                self.status.showMessage("Control widgets require a writable channel")
                return
            if widget_type not in channel.allowed_widget_types:
                widget_type = channel.default_widget_type
            add_layout_widget(
                self.project_live_layout,
                channel.channel_id,
                widget_type,
                title=channel.display_name,
                unit=channel.unit,
            )
            self._save_project_layout()
            self._refresh_layout_widgets()
            self._refresh_project_preview()

        def _refresh_layout_widgets(self) -> None:
            if self.layout_widget_list is None or self.project_live_layout is None:
                return
            selected = self._selected_layout_widget_id()
            self.layout_widget_list.clear()
            for widget in self.project_live_layout.widgets:
                channel = self.project_channel_map.get(widget.channel_id)
                title = widget.title or (channel.display_name if channel else widget.channel_id)
                item = QtWidgets.QListWidgetItem(f"{widget.id}: {title} ({widget.widget_type})")
                item.setData(QtCore.Qt.UserRole, widget.id)
                self.layout_widget_list.addItem(item)
                if selected and widget.id == selected:
                    item.setSelected(True)
            self._load_selected_widget_properties()

        def _load_selected_widget_properties(self) -> None:
            if self.project_live_layout is None:
                return
            widget_id = self._selected_layout_widget_id()
            widget = self._get_layout_widget(widget_id)
            if widget is None:
                return
            if self.widget_type_combo:
                index = self.widget_type_combo.findText(widget.widget_type)
                self.widget_type_combo.setCurrentIndex(max(0, index))
            if self.widget_title_edit:
                self.widget_title_edit.setText(widget.title)
            if self.widget_unit_edit:
                self.widget_unit_edit.setText(widget.unit)
            if self.widget_x_spin:
                self.widget_x_spin.setValue(widget.x)
            if self.widget_y_spin:
                self.widget_y_spin.setValue(widget.y)
            if self.widget_w_spin:
                self.widget_w_spin.setValue(widget.w)
            if self.widget_h_spin:
                self.widget_h_spin.setValue(widget.h)

        def _apply_widget_properties(self) -> None:
            if self.project_live_layout is None:
                return
            widget_id = self._selected_layout_widget_id()
            if not widget_id:
                return
            widget_type = self.widget_type_combo.currentText() if self.widget_type_combo else "numeric"
            widget = self._get_layout_widget(widget_id)
            channel = self.project_channel_map.get(widget.channel_id if widget else "")
            if widget_type == "control" and channel is not None and not channel.writable:
                self.status.showMessage("Control widgets require a writable channel")
                return
            update_widget_type(self.project_live_layout, widget_id, widget_type)
            update_widget_properties(
                self.project_live_layout,
                widget_id,
                title=self.widget_title_edit.text() if self.widget_title_edit else "",
                unit=self.widget_unit_edit.text() if self.widget_unit_edit else "",
            )
            move_widget(
                self.project_live_layout,
                widget_id,
                self.widget_x_spin.value() if self.widget_x_spin else 0,
                self.widget_y_spin.value() if self.widget_y_spin else 0,
                self.widget_w_spin.value() if self.widget_w_spin else 2,
                self.widget_h_spin.value() if self.widget_h_spin else 1,
            )
            self._save_project_layout()
            self._refresh_layout_widgets()
            self._refresh_project_preview()

        def _remove_selected_widget(self) -> None:
            if self.project_live_layout is None:
                return
            widget_id = self._selected_layout_widget_id()
            if widget_id and remove_widget(self.project_live_layout, widget_id):
                self._save_project_layout()
                self._refresh_layout_widgets()
                self._refresh_project_preview()

        def _save_project_layout(self) -> None:
            if self.project_live_layout is None or self.project_root is None or self.project_channel_catalog is None:
                return
            save_project_live_layout(self.project_root, self.project_live_layout)
            validation = validate_project_live_layout(self.project_live_layout, self.project_channel_catalog)
            text = "; ".join(validation["errors"] + validation["warnings"])
            if self.layout_validation_label:
                self.layout_validation_label.setText(text or "layout valid")
            self.status.showMessage(f"Saved project live layout: {self.project_root / 'artefacts' / 'live_layout.toml'}")

        def _refresh_project_preview(self) -> None:
            if self.project_preview_layout is None or self.project_live_layout is None:
                return
            for parameter, widgets in self.project_route_widgets.items():
                routes = self.param_routes.get(parameter, [])
                self.param_routes[parameter] = [widget for widget in routes if widget not in widgets]
            self.project_route_widgets = {}
            while self.project_preview_layout.count():
                item = self.project_preview_layout.takeAt(0)
                widget = item.widget()
                if widget:
                    widget.deleteLater()
            for widget_spec in self.project_live_layout.widgets:
                channel = self.project_channel_map.get(widget_spec.channel_id)
                if channel is None:
                    widget = QtWidgets.QLabel(f"Missing channel: {widget_spec.channel_id}")
                elif widget_spec.widget_type == "control" and channel.writable:
                    widget = ProjectControlWidget(widget_spec, channel, self._send_tx_control)
                else:
                    widget = ProjectValueWidget(widget_spec, channel)
                    if channel.parameter:
                        self.param_routes.setdefault(channel.parameter, []).append(widget)
                        self.project_route_widgets.setdefault(channel.parameter, []).append(widget)
                self.project_preview_layout.addWidget(widget, widget_spec.y, widget_spec.x, widget_spec.h, widget_spec.w)

        def _get_layout_widget(self, widget_id: Optional[str]) -> Optional[LayoutWidget]:
            if not widget_id or self.project_live_layout is None:
                return None
            for widget in self.project_live_layout.widgets:
                if widget.id == widget_id:
                    return widget
            return None

        def _send_tx_control(self, channel: Channel, value) -> dict:
            if not isinstance(self.stream_source, NetworkStreamSource):
                raise RuntimeError("TX control requires network mode and an active session")
            return send_control_command(
                self.stream_source.host,
                int(self.stream_source.control_port or 0),
                "can_set_signal",
                session={"slot": self.stream_source.slot, "session_token": self.stream_source.session_token},
                timeout=5.0,
                network=channel.network,
                message=channel.message,
                signal=channel.signal,
                value=float(value),
            )

        def _pump_queue(self) -> None:
            while True:
                try:
                    frame = self.queue.get_nowait()
                except queue.Empty:
                    break
                if isinstance(frame, dict) and frame.get("type") == "error":
                    message = frame.get("message", "live stream error")
                    self.status.showMessage(message)
                    self._update_diag_label(note=message, immediate=True)
                    continue
                if isinstance(frame, dict) and frame.get("type") == "closed":
                    message = frame.get("message", "live stream closed")
                    self.status.showMessage(message)
                    self._update_diag_label(note=message, immediate=True)
                    continue
                if isinstance(frame, dict) and frame.get("type") == "info":
                    message = frame.get("message", "")
                    self.status.showMessage(message)
                    self._update_diag_label(note=message, immediate=True)
                    continue
                self._handle_frame(frame)
            self._update_diag_label()

        def _handle_frame(self, frame: dict) -> None:
            self._record_frame_tick()
            if "values" in frame:
                for entry in frame.get("values", []):
                    self._update_parameter(entry)
                return
            self._update_parameter(frame)

        def _update_parameter(self, entry: dict) -> None:
            parameter = entry.get("parameter")
            value = entry.get("value")
            if parameter not in self.param_routes or value is None:
                return
            for widget in self.param_routes[parameter]:
                widget.update_value(float(value), entry)
            self.status.showMessage(f"Last update: {parameter} = {float(value):.3f}")
            self._update_diag_label()

        def _record_frame_tick(self) -> None:
            now = time.monotonic()
            if self._last_frame_time is not None:
                self._frame_intervals.append(now - self._last_frame_time)
            self._last_frame_time = now

        def _update_diag_label(self, note: Optional[str] = None, *, immediate: bool = False) -> None:
            now = time.monotonic()
            if not immediate and (now - self._last_diag_update) < 0.5:
                return
            if note:
                self._status_note = note
                self._note_expiry = now + 5.0
            elif self._status_note and now > self._note_expiry:
                self._status_note = ""
            fps_text = "--"
            if self._frame_intervals:
                avg = sum(self._frame_intervals) / max(1, len(self._frame_intervals))
                if avg > 0:
                    fps_text = f"{1.0 / avg:.1f}"
            age_text = "--"
            if self._last_frame_time is not None:
                age_text = f"{max(0.0, now - self._last_frame_time):.1f}s"
            queue_size = self.queue.qsize()
            parts = [f"fps {fps_text}", f"age {age_text}", f"queue {queue_size}"]
            if self._status_note:
                parts.append(self._status_note)
            self.diag_label.setText(" | ".join(parts))
            self._last_diag_update = now
            diag_text = self.diag_label.text()
            if diag_text != self._diag_last_text and (immediate or (now - self._diag_last_logged) > 2.0):
                snapshots = build_debug_snapshots(self.debug_context)
                log_event(
                    "live_gui_diag",
                    layout=self.manager.layout.layout_id,
                    page=self.manager.current_page_id,
                    text=diag_text,
                    **snapshots,
                )
                self._diag_last_text = diag_text
                self._diag_last_logged = now

        def closeEvent(self, event) -> None:  # pragma: no cover - GUI callback
            if self.stream_source:
                try:
                    self.stream_source.stop()
                    self.stream_source.join(timeout=1.0)
                except Exception:
                    pass
            if self.heartbeat_thread:
                try:
                    self.heartbeat_thread.stop()
                    self.heartbeat_thread.join(timeout=1.0)
                except Exception:
                    pass
            snapshots = build_debug_snapshots(self.debug_context)
            log_event(
                "live_gui_closed",
                layout=self.manager.layout.layout_id,
                page=self.manager.current_page_id,
                diag=self.diag_label.text(),
                **snapshots,
            )
            super().closeEvent(event)


def _resolve_dynamic_table(manager: LayoutManager, page_id: Optional[str], explicit_path: Optional[Path]) -> tuple[List[dict], Optional[Path]]:
    if explicit_path:
        path = explicit_path if explicit_path.is_absolute() else Path.cwd() / explicit_path
        return load_dynamic_table_entries(path), path
    page = page_id or manager.current_page_id
    artifact = manager.build_dynamic_table(page)
    state_dir = REPO_ROOT / "sysadmin" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    safe_page = (page or "page").replace("/", "_")
    target = state_dir / f"dynamic_table_preview_{safe_page}.toml"
    artifact.write(target)
    return artifact.entries, target


def _resolve_registry_entry(registry_path: Path, device_name: str) -> Optional[dict]:
    if not registry_path.exists():
        return None
    target = device_name.lower()
    for entry in load_registry_entries(registry_path):
        alias = (entry.get("alias") or "").lower()
        device_id = (entry.get("device_id") or "").lower()
        if target in {alias, device_id}:
            return entry
    return None


def _should_use_network(args) -> bool:
    return bool(args.use_network or args.device or args.host)


def _resolve_network_source(args, queue_obj: queue.Queue, cfg, *, debug_context: Optional[dict] = None) -> Optional[threading.Thread]:
    if not _should_use_network(args):
        return None
    registry_path = args.registry or Path(cfg["paths"]["registry"])
    registry_path = registry_path if registry_path.is_absolute() else Path.cwd() / registry_path
    entry = None
    if args.device:
        entry = _resolve_registry_entry(registry_path, args.device)
        if not entry:
            raise SystemExit(f"Device '{args.device}' not found in registry {registry_path}")
    host = args.host
    live_port = args.live_port
    control_port = args.control_port
    if entry:
        host = host or entry.get("ip") or entry.get("host_ip")
        live_port = live_port or entry.get("live_port")
        control_port = control_port or entry.get("port")
    if not host:
        raise SystemExit("Host is required for network streaming (provide --device or --host).")
    live_port = int(live_port or cfg["network"]["live_port"])
    control_port = int(control_port or cfg["network"]["control_port"])
    sessions_path = args.sessions_file or Path(DEFAULT_SESSIONS_FILE)
    sessions_path = sessions_path if sessions_path.is_absolute() else Path.cwd() / sessions_path
    slot = args.slot
    session_token = args.session_token
    device_key = None
    if entry:
        device_key = entry.get("device_id") or entry.get("alias")
    if args.device and not device_key:
        device_key = args.device
    if session_token is None:
        key = device_key or args.device
        if not key:
            raise SystemExit("Provide --device or --session-token to authenticate.")
        session = get_session(key, sessions_path)
        if not session and entry:
            session = get_session(entry.get("device_id", ""), sessions_path)
        if not session:
            raise SystemExit(f"No active session stored for '{key}'. Connect via SysAdmin first.")
        slot = slot if slot is not None else int(session.get("slot", -1))
        session_token = session.get("session_token")
    if slot is None or session_token is None:
        raise SystemExit("Slot and session token required for network streaming.")
    stats = None
    stats_path = args.stats_path
    if stats_path is None:
        stats_path = REPO_ROOT / "sysadmin" / "state" / "live_stream_stats.json"
    if stats_path:
        if not stats_path.is_absolute():
            stats_path = Path.cwd() / stats_path
        stats = StreamStats(
            stats_path,
            interval=float(args.stats_interval),
            meta={
                "host": str(host),
                "port": int(live_port),
                "control_port": int(control_port),
                "slot": int(slot),
                "device": args.device or device_key or "",
            },
        )
    return NetworkStreamSource(
        str(host),
        live_port,
        control_port,
        int(slot),
        str(session_token),
        queue_obj,
        debug_context=debug_context,
        stats=stats,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Preview SysAdmin live-layout pages with a PySide6 stub.")
    parser.add_argument("--layout-id", help="Layout identifier registered in layout_manager.toml")
    parser.add_argument("--layout-file", type=Path, help="Explicit layout.toml path")
    parser.add_argument("--page", help="Page ID to render")
    parser.add_argument("--dynamic-table", type=Path, help="Use an existing dynamic_table TOML instead of regenerating")
    parser.add_argument("--project-root", type=Path, help="Project root for Channel Browser and live_layout.toml editor")
    parser.add_argument("--dummy-stream", action="store_true", help="Start a dummy JSON-line stream for preview")
    parser.add_argument("--interval", type=float, default=0.5, help="Dummy stream interval in seconds")
    parser.add_argument("--device", help="Device alias/ID for live streaming (requires active session)")
    parser.add_argument("--registry", type=Path, help="FindSys registry path (defaults to sysadmin config)")
    parser.add_argument("--host", help="Live stream host override")
    parser.add_argument("--live-port", type=int, help="Live stream TCP port override")
    parser.add_argument("--control-port", type=int, help="Control port override for heartbeat keepalive")
    parser.add_argument("--slot", type=int, help="Slot ID (defaults to stored session slot)")
    parser.add_argument("--sessions-file", type=Path, default=Path(DEFAULT_SESSIONS_FILE), help="Path to session cache")
    parser.add_argument("--session-token", help="Session token override (otherwise pulled from session cache)")
    parser.add_argument("--use-network", action="store_true", help="Force network streaming when only host/slot/token are provided")
    parser.add_argument("--device-root", type=Path, help="Device root for debugging snapshots")
    parser.add_argument("--stats-path", type=Path, help="Where to write live stream stats (JSON).")
    parser.add_argument("--stats-interval", type=float, default=1.0, help="Stats write interval in seconds.")
    parser.add_argument("--no-heartbeat", action="store_true", help="Disable heartbeat keepalive while GUI runs.")
    parser.add_argument("--heartbeat-interval", type=float, default=2.0, help="Heartbeat interval in seconds.")
    args = parser.parse_args()

    if QtWidgets is None:  # pragma: no cover - CLI fallback
        raise SystemExit("PySide6 is not installed. Install it via 'pip install PySide6' to run the live GUI.")

    cfg = load_sysadmin_config()
    registry_value = args.registry or Path(cfg["paths"]["registry"])
    if not registry_value.is_absolute():
        registry_value = Path.cwd() / registry_value
    args.registry = registry_value
    if args.dynamic_table and not args.dynamic_table.is_absolute():
        args.dynamic_table = Path.cwd() / args.dynamic_table
    if args.project_root and not args.project_root.is_absolute():
        args.project_root = Path.cwd() / args.project_root
    if args.sessions_file and not args.sessions_file.is_absolute():
        args.sessions_file = Path.cwd() / args.sessions_file
    if args.device_root and not args.device_root.is_absolute():
        args.device_root = Path.cwd() / args.device_root
    if args.stats_path and not args.stats_path.is_absolute():
        args.stats_path = Path.cwd() / args.stats_path
    if args.control_port is None:
        args.control_port = int(cfg["network"]["control_port"])

    layout_id = args.layout_id or cfg["layout"]["default_id"]
    default_page = args.page or cfg["layout"]["default_page"]
    manager = LayoutManager(layout_id=layout_id, layout_file=args.layout_file, default_page=default_page)
    if args.page:
        try:
            manager.set_current_page(args.page)
        except ValueError as exc:
            raise SystemExit(str(exc)) from exc

    entries, table_path = _resolve_dynamic_table(manager, manager.current_page_id, args.dynamic_table)
    if not entries and not args.project_root:
        raise SystemExit("Dynamic table contains no entries - add bindings to the selected page.")

    debug_context = None
    if args.device or args.device_root:
        debug_context = {
            "registry": args.registry,
            "device_alias": args.device,
            "device_root": args.device_root,
        }

    queue_obj = queue.Queue()
    stream_source = None
    if not args.dummy_stream and _should_use_network(args):
        start_session_watchdog(args.registry, args.sessions_file)
        stream_source = _resolve_network_source(args, queue_obj, cfg, debug_context=debug_context)
    if stream_source is None:
        stream_source = DummyStreamSource(entries, queue_obj, interval=args.interval)
    heartbeat_thread = None
    if isinstance(stream_source, NetworkStreamSource) and not args.no_heartbeat:
        control_port = stream_source.control_port or int(args.control_port)
        heartbeat_thread = HeartbeatThread(
            stream_source.host,
            int(control_port),
            int(stream_source.slot),
            str(stream_source.session_token),
            float(args.heartbeat_interval),
            debug_context=debug_context,
        )
    source_text = "Source: dummy"
    if isinstance(stream_source, NetworkStreamSource):
        source_text = f"Source: network {stream_source.host}:{stream_source.port} slot {stream_source.slot}"
    elif isinstance(stream_source, DummyStreamSource):
        source_text = f"Source: dummy (interval {args.interval:.2f}s)"

    app = QtWidgets.QApplication(sys.argv)
    window = DashboardWindow(
        manager,
        manager.current_page_id,
        entries=entries,
        table_path=table_path,
        source_text=source_text,
        stream_source=stream_source,
        queue_obj=queue_obj,
        debug_context=debug_context,
        heartbeat_thread=heartbeat_thread,
        project_root=args.project_root,
    )
    window.resize(960, 640)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
