"""Separate experimental FindSys and SysAdmin Qt workspaces."""
from collections import deque
import json
from pathlib import Path
import sys
from time import monotonic_ns

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QProcess, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy,
                               QTableView, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from engineering.ui.desktop_services import DesktopServices, endpoint, identity
from engineering.ui.qt_shell import Shell, Trace, heading


def panel(*widgets):
    view = QWidget()
    layout = QVBoxLayout(view)
    for widget in widgets:
        if isinstance(widget, QLabel) and not isinstance(widget, Trace):
            widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(widget, 1 if isinstance(widget, Trace) else 0)
    return view


def button(text, action):
    widget = QPushButton(text)
    widget.clicked.connect(action)
    return widget


def details():
    widget = QPlainTextEdit()
    widget.setReadOnly(True)
    return widget


def show_json(widget, value):
    widget.setPlainText(json.dumps(value, ensure_ascii=False, indent=2))


class FindSys(Shell):
    def __init__(self, *, address="127.0.0.1:7500", layout=None):
        super().__init__("FindSys", layout=layout)
        self.service = DesktopServices()
        self.rows = []
        self.endpoints = QLineEdit(address)
        self.endpoints.setPlaceholderText("127.0.0.1:7500, 127.0.0.1:7501")
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Device UUID", "Firmware", "Catalog generation", "Endpoint", "Admission"])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self.properties)
        self.info = details()
        self.dock("Device properties", self.info)
        self.setCentralWidget(panel(heading("FindSys"), QLabel("Virtual ECU endpoints"),
                                    self.endpoints, button("Refresh discovery", self.refresh),
                                    self.table, button("Connect selected in SysAdmin", self.open_selected),
                                    button("Connect to manual endpoint in SysAdmin", self.manual)))
        self.restore_workspace()

    def refresh(self):
        requests = self.endpoints.text()
        self.submit(lambda: self.service.discover([endpoint(value) for value in requests.split(",")]),
                    self.set_devices)

    def set_devices(self, result):
        self.rows, failures = result
        self.table.setRowCount(len(self.rows))
        for index, (key, device, state) in enumerate(self.rows):
            row = (str(key), device.firmware if device else "—", str(device.generation) if device else "—",
                   ":".join(map(str, device.endpoint)) if device else "—", state)
            for column, value in enumerate(row):
                self.table.setItem(index, column, QTableWidgetItem(value))
        self.table.resizeColumnsToContents()
        self.statusBar().showMessage(" · ".join(failures) or f"{len(self.rows)} devices")

    def properties(self):
        row = self.table.currentRow()
        if 0 <= row < len(self.rows):
            _, device, state = self.rows[row]
            show_json(self.info, (identity(device) | {"capabilities": sorted(device.capabilities), "admission": state})
                      if device else {"admission": state})

    def _launch(self, address, expected=None):
        args = ["-m", "engineering.ui", "sysadmin", "--endpoint", address]
        if expected is not None:
            args += ["--expected", json.dumps(identity(expected))]
        result = QProcess.startDetached(sys.executable, args)
        if not result[0]:
            self.report(RuntimeError("Could not start SysAdmin"))

    def open_selected(self):
        row = self.table.currentRow()
        if row < 0:
            return
        _, device, state = self.rows[row]
        if not device or state != "Compatible":
            self.report(ValueError(state))
            return

        def verify():
            if not self.service.verify_discovered(device):
                raise ValueError("Discovery changed, refresh before connecting")
            return device
        self.submit(verify, lambda item: self._launch(":".join(map(str, item.endpoint)), item))

    def manual(self):
        value = self.endpoints.text().strip()
        try:
            endpoint(value)
        except ValueError as error:
            self.report(error)
        else:
            self._launch(value)


class CatalogModel(QAbstractTableModel):
    fields = ("name", "kind", "unit", "owner")

    def __init__(self):
        super().__init__()
        self.rows = []

    def reset(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.fields)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and orientation == Qt.Orientation.Horizontal:
            return self.fields[section].title()
        return None

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if role == Qt.ItemDataRole.DisplayRole and index.isValid():
            return self.rows[index.row()].get(self.fields[index.column()], "")
        return None


class SysAdmin(Shell):
    def __init__(self, *, address="127.0.0.1:7500", expected=None, layout=None):
        super().__init__("SysAdmin", layout=layout)
        self.service = DesktopServices()
        self.device = None
        self.credential = ""
        self.expected = expected
        self.live_active = self.polling = self.starting = self.connecting = False
        self.points = deque(maxlen=512)
        self.time0 = None
        self.sample_time = None
        self.source = "Signal.Value1"
        self.endpoint_input = QLineEdit(address)
        self.key = QLineEdit()
        self.key.setPlaceholderText("Engineering credential")
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.connection = QLabel("Disconnected")
        self.summary = QLabel("No connected device")
        self.summary.setWordWrap(True)
        self.setCentralWidget(panel(heading("SysAdmin"), self.endpoint_input, self.key,
                                    button("Connect", self.connect_device), button("Disconnect", self.disconnect_device), self.connection,
                                    button("Refresh system status", self.refresh_status),
                                    self.summary))
        self.model = CatalogModel()
        self.filtered = QSortFilterProxyModel(self)
        self.filtered.setSourceModel(self.model)
        self.filtered.setFilterCaseSensitivity(Qt.CaseInsensitive)
        search = QLineEdit()
        search.setPlaceholderText("Filter Catalog by name")
        search.textChanged.connect(self.filtered.setFilterFixedString)
        self.catalog = QTableView()
        self.catalog.setModel(self.filtered)
        self.catalog.verticalHeader().hide()
        self.catalog.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.catalog.horizontalHeader().setStretchLastSection(True)
        self.dock("Channel Browser", panel(search, self.catalog), Qt.LeftDockWidgetArea)
        self.properties = details()
        self.dock("Properties", self.properties)
        self.catalog.selectionModel().currentChanged.connect(self.show_properties)
        self.diagnostic = details()
        self.dock("Diagnostics", panel(button("Read System Core", self.read_diagnostics), self.diagnostic)).hide()
        self.trace = Trace()
        self.value = QLabel("No subscription")
        self.provenance = QLabel()
        self.age = QLabel()
        self.provenance.setWordWrap(True)
        self.live_dock = self.dock("Live Measurement", panel(button("Subscribe to selected signal", self.start_live),
                                                             self.value, self.age, self.provenance, self.trace),
                                   Qt.BottomDockWidgetArea)
        self.live_dock.visibilityChanged.connect(self.display_visibility)
        self.recording_name = QLineEdit("engineering-session")
        self.record_state = QLabel("Recording status unavailable")
        self.record_dock = self.dock("Recording", panel(self.recording_name,
                                                       button("Start recording", self.record_start),
                                                       button("Stop recording", self.record_stop),
                                                       button("Read recording status", self.record_status),
                                                       self.record_state))
        self.calibration_dock = self.make_calibration()
        self.deployment_dock = self.make_deployment()
        self.tabifyDockWidget(self.record_dock, self.calibration_dock)
        self.tabifyDockWidget(self.record_dock, self.deployment_dock)
        self.record_dock.raise_()
        self.timer = QTimer(self)
        self.timer.setInterval(125)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.restore_workspace()

    def cleanup(self):
        self.service.close_live()

    def connect_device(self):
        if self.connecting:
            return
        self.stop_live()
        self.connecting = True
        self.device = None
        self.connection.setText("Connecting…")
        address, key, expected = self.endpoint_input.text(), self.key.text(), self.expected

        def work():
            device = self.service.identify(endpoint(address))
            if expected and identity(device) != expected:
                raise ValueError("Device changed since discovery")
            return device, self.service.catalog_and_status(device, key)

        def connected(result):
            self.connecting = False
            self.device, (rows, status) = result
            self.credential = key
            self.key.clear()
            self.model.reset(rows)
            self.catalog.setColumnWidth(0, 230)
            self.connection.setText(f"{self.device.firmware} · Catalog generation {self.device.generation}")
            self.set_status(status)
            self.statusBar().showMessage("Connected")

        def failed(error):
            self.connecting = False
            self.connection.setText("Disconnected")
            self.model.reset([])
            self.summary.setText("No connected device")
            self.properties.clear()
            self.report(error)

        self.submit(work, connected, failed)

    def disconnect_device(self):
        if self.connecting:
            self.report(ValueError("Connection request is still in progress"))
            return
        self.stop_live()
        self.device = None
        self.credential = ""
        self.model.reset([])
        self.connection.setText("Disconnected")
        self.summary.setText("No connected device")
        self.properties.clear()

    def request(self, command, done, **fields):
        device, key = self.device, self.credential
        if not device:
            self.report(ValueError("Connect to a Virtual ECU first"))
            return
        self.submit(lambda: self.service.request(device, key, command, **fields), done)

    def set_status(self, result):
        health = result["health"]
        values = [f"{name.title()}  {value if isinstance(value, str) else (value.get('quality', 'Available') if value else 'Unavailable')}"
                  for name, value in health.items()]
        self.summary.setText(f"{result['operating']}\n" + "\n".join(values))

    def refresh_status(self):
        self.request("system-status", self.set_status)

    def read_diagnostics(self):
        self.request("diagnostics", lambda samples: show_json(self.diagnostic, samples))

    def selection(self):
        index = self.filtered.mapToSource(self.catalog.currentIndex())
        return self.model.rows[index.row()] if index.isValid() else None

    def show_properties(self, *_):
        show_json(self.properties, self.selection() or {})

    def start_live(self):
        device, key, row = self.device, self.credential, self.selection()
        if self.starting or self.live_active:
            return
        if not device or not row or row["name"] != self.source:
            self.report(ValueError("Select Signal.Value1, the admitted signal in this host adapter"))
            return
        self.starting = True
        self.points.clear()
        self.time0 = None
        self.trace.series([], row["unit"])
        unit = row["unit"]

        def started(_):
            self.starting = False
            if self.live_dock.isVisible() and self.device == device and not self.closing:
                self.live_active = True
                self.trace.unit = unit
                self.value.setText("Waiting for native samples")
            else:
                self.submit(self.service.close_live)

        def failed(error):
            self.starting = False
            self.report(error)

        self.submit(lambda: self.service.start_live(device, key, self.source), started, failed)

    def stop_live(self):
        if self.live_active:
            self.live_active = False
            self.submit(self.service.close_live)
        self.sample_time = None
        self.points.clear()
        self.value.setText("No subscription")
        self.provenance.clear()
        self.age.clear()
        self.trace.series([], self.trace.unit)

    def display_visibility(self, visible):
        if not visible and not self.closing:
            self.stop_live()

    def poll(self):
        if not self.live_active or self.polling or self.closing:
            return
        self.polling = True

        def received(reply):
            self.polling = False
            if not self.live_active:
                return
            rows, dropped = reply
            for index, (value, row) in enumerate(rows):
                timestamp = row["source_ns"]
                if self.time0 is None:
                    self.time0 = timestamp
                x = (timestamp - self.time0) * 1e-9
                if index == 0 and dropped:
                    self.points.append((x, float("nan")))
                self.points.append((x, value if row["quality"] & 1 else float("nan")))
                self.sample_time = monotonic_ns()
                self.value.setText(f"{value:.6g} {self.trace.unit}  ·  {self.source}" if row["quality"] & 1
                                   else "Invalid sample")
                self.provenance.setText(f"Quality 0x{row['quality']:02x} · source node {row['node']} / core {row['core']} / task {row['task']}\n"
                                        f"Boot {row['boot']} · generation {row['generation']} · commit {row['commit']}\n"
                                        f"Source {timestamp} ns · dispatch {row['dispatch_ns']} ns · sequence {row['source_seq']}")
            self.trace.series(self.points, self.trace.unit)
            if self.sample_time is not None:
                elapsed = (monotonic_ns() - self.sample_time) / 1e6
                self.age.setText(f"{elapsed:.0f} ms since local receipt")
                if elapsed > 1000:
                    self.value.setText("No recent samples")
            if dropped:
                self.statusBar().showMessage(f"Measurement queue dropped {dropped} samples")

        def failed(error):
            self.polling = False
            self.stop_live()
            self.report(error)

        self.submit(self.service.poll_live, received, failed)

    def record_start(self):
        self.request("record-start", self.set_recording, name=self.recording_name.text())

    def record_stop(self):
        self.request("record-stop", self.set_recording)

    def record_status(self):
        self.request("record-status", self.set_recording)

    def set_recording(self, result):
        self.record_state.setText(result["status"])

    def make_calibration(self):
        self.parameter = details()
        self.calibration_result = QLabel("Select a Catalog parameter, curve or map")
        self.coordinates = QLineEdit("1,1")
        self.cell_value = QLineEdit()
        self.cell_value.setPlaceholderText("New numerical value")
        self.rollback_revision = QLineEdit()
        self.rollback_revision.setPlaceholderText("Previously active dataset revision")
        return self.dock("Calibration", panel(button("Inspect selected parameter", self.inspect_parameter),
                                              self.parameter, QLabel("Curve index or map row,column"),
                                              self.coordinates, self.cell_value,
                                              button("Prepare and apply selected value", self.apply_cell),
                                              self.rollback_revision,
                                              button("Apply previous revision", self.rollback_calibration),
                                              self.calibration_result))

    def inspect_parameter(self):
        if row := self.selection():
            self.request("parameter", lambda value: show_json(self.parameter, value), object=row["object_id"])

    def apply_cell(self):
        row, device, key = self.selection(), self.device, self.credential
        if not device or not row or row["kind"] not in {"parameter", "curve", "map"}:
            self.report(ValueError("Select an admitted scalar, curve or map"))
            return
        try:
            kind = row["kind"]
            coordinates = [] if kind == "parameter" else [int(i) for i in self.coordinates.text().split(",")]
            value = json.loads(self.cell_value.text())
            if len(coordinates) != {"parameter": 0, "curve": 1, "map": 2}[kind]:
                raise ValueError("Enter the coordinates for the selected calibration object")
        except ValueError as error:
            self.report(error)
            return
        self.submit(lambda: self.service.apply_calibration(device, key, kind=kind, object_id=row["object_id"],
                                                           coordinates=coordinates, value=value),
                    self.calibration_outcome)

    def rollback_calibration(self):
        device, key, revision = self.device, self.credential, self.rollback_revision.text().strip()
        if not device or not revision:
            self.report(ValueError("Connect and enter a previously active revision"))
            return
        self.submit(lambda: self.service.apply_calibration(device, key, kind="rollback", revision=revision),
                    self.calibration_outcome)

    def calibration_outcome(self, result):
        self.calibration_result.setText(f"{result[0]} · Revision {result[1]}")

    def make_deployment(self):
        self.manifest = QLineEdit()
        self.manifest.setPlaceholderText("Path to admitted deployment manifest")
        self.deployment = details()
        actions = QHBoxLayout()
        for op in ("status", "stage", "validate", "activate", "rollback"):
            actions.addWidget(button(op.title(), lambda _, action=op: self.deploy(action)))
        commands = QWidget()
        commands.setLayout(actions)
        return self.dock("Deployment", panel(self.manifest, commands,
                                             button("Upload component…", self.upload), self.deployment))

    def deploy(self, operation):
        device, key, manifest = self.device, self.credential, self.manifest.text()
        if not device or "prelinked-deployment" not in device.capabilities:
            self.report(ValueError("Deployment capability unavailable for this connection"))
            return
        if operation in {"activate", "rollback"} and QMessageBox.question(
                self, "Deployment", f"{operation.title()} the selected manifest?") != QMessageBox.Yes:
            return
        self.submit(lambda: self.service.deploy(device, key, operation, manifest),
                    lambda value: show_json(self.deployment, value))

    def upload(self):
        device, key, manifest = self.device, self.credential, self.manifest.text()
        if not device or "prelinked-deployment" not in device.capabilities:
            self.report(ValueError("Deployment capability unavailable for this connection"))
            return
        artifact, _ = QFileDialog.getOpenFileName(self, "Select admitted component")
        if artifact:
            self.submit(lambda: self.service.upload(device, key, manifest, artifact),
                        lambda value: show_json(self.deployment, value))
