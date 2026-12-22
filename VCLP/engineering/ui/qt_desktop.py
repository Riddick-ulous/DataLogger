"""Separate experimental FindSys and SysAdmin Qt workspaces."""
from dataclasses import replace
import json
from pathlib import Path
import sys

from PySide6.QtCore import QProcess, QSortFilterProxyModel, Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QSizePolicy,
                               QSpinBox, QTableWidget, QTableWidgetItem, QTreeView, QVBoxLayout, QWidget)

from engineering.sysadmin.can_routes import preview_route
from engineering.sysadmin.tx_profile import compile_route as preview_tx_route
from engineering.sysadmin import project
from engineering.ui.calibration_workbench import Workbench
from engineering.ui.can_monitor import CanMonitor
from engineering.ui.catalog_browser import CatalogModel, signal_compatible
from engineering.ui.desktop_services import DesktopServices, endpoint, identity
from engineering.ui.legacy_layout import migrate_live_layout, read_layout_file
from engineering.ui.live_display import DisplayRegistry, LiveDisplay
from engineering.ui.qt_shell import Shell, Trace, heading
from engineering.ui.workspace import DisplayConfig, KINDS, MAX_DISPLAYS, load_workspace, save_workspace


def panel(*widgets):
    view = QWidget()
    layout = QVBoxLayout(view)
    for widget in widgets:
        if isinstance(widget, QLabel) and not isinstance(widget, Trace):
            widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        layout.addWidget(widget, 1 if isinstance(widget, Trace) else 0)
    if not any(widget.sizePolicy().verticalPolicy() in (QSizePolicy.Policy.Expanding,
                   QSizePolicy.Policy.MinimumExpanding) or isinstance(widget, Trace) for widget in widgets):
        layout.addStretch(1)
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


class SysAdmin(Shell):
    def __init__(self, *, address="127.0.0.1:7500", expected=None, layout=None):
        super().__init__("SysAdmin", layout=layout)
        self.service = DesktopServices()
        self.device = None
        self.credential = ""
        self.expected = expected
        self.connecting = False
        self.connection_version = 0
        self.registry = DisplayRegistry(lambda config: LiveDisplay(self, config))
        self.workspace_menu.addAction('Import MCU_Sim Live layout…', self.import_legacy_live)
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
        self.filtered.setRecursiveFilteringEnabled(True)
        self.filtered.setFilterRole(Qt.ItemDataRole.UserRole)
        search = QLineEdit()
        search.setPlaceholderText('Search name, source, owner or UUID')
        search.textChanged.connect(self.filter_catalog)
        self.catalog = QTreeView()
        self.catalog.setModel(self.filtered)
        self.catalog.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.catalog.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.catalog.setDragEnabled(True)
        self.catalog.setUniformRowHeights(True)
        self.catalog.header().setStretchLastSection(True)
        self.display_kind = QComboBox()
        self.display_kind.addItems(KINDS)
        self.dock('Channel Browser', panel(search, self.catalog, self.display_kind,
                                          button('Add display from selection', self.add_selected_display)), Qt.LeftDockWidgetArea)
        self.properties = details()
        self.dock('Properties', self.properties)
        self.catalog.selectionModel().currentChanged.connect(self.show_properties)
        self.diagnostic = details()
        self.dock('Diagnostics', panel(button('Read System Core', self.read_diagnostics),
                                       button('Read authored SIL state', self.read_authored_diagnostics),
                                       self.diagnostic)).hide()
        self.recording_name = QLineEdit("engineering-session")
        self.record_state = QLabel("Recording status unavailable")
        self.record_interval = QSpinBox()
        self.record_interval.setRange(1, 2_147_483_647)
        self.record_interval.setValue(20)
        self.record_interval.setSuffix(" ms")
        self.record_details = details()
        self.record_dock = self.dock("Recording", panel(self.recording_name,
                                                       button("Start default recording", self.record_start),
                                                       QLabel("Selected Catalog signals · storage interval"),
                                                       self.record_interval,
                                                       button("Start recording selected signals", self.record_selected),
                                                       button("Stop recording", self.record_stop),
                                                       button("Read recording status", self.record_status),
                                                       self.record_state, self.record_details))
        self.workbench = Workbench(self)
        self.workbench_dock = self.dock('Calibration Workbench', self.workbench)
        self.workbench_dock.hide()
        self.centralWidget().layout().insertWidget(2, button("Calibration Workbench", self.workbench_dock.show))
        self.calibration_dock = self.make_calibration()
        self.dock('Signal stimulation', self.make_stimulation()).hide()
        self.deployment_dock = self.make_deployment()
        self.dbc_dock = self.make_dbc_manager()
        self.project_path = None
        self.project_editor = QPlainTextEdit()
        self.project_editor.textChanged.connect(self.refresh_tx_routes)
        self.project_report = details()
        self.project_result = None
        self.dock("Project", panel(button("Create project…", self.new_project),
                                   button("Open project…", self.open_project),
                                   self.project_editor, button("Select DBC…", self.choose_project_dbc),
                                   button("Save project", self.save_project),
                                   button("Save project workspace", self.save_project_workspace),
                                   button("Restore project workspace", self.restore_project_workspace),
                                   button("Build Host bundle", self.build_project),
                                   button("Build split Host bundle", lambda: self.build_project(distributed=True)),
                                   button("Run local Host smoke…", self.smoke_project),
                                   self.project_report)).hide()
        self.can_monitor = CanMonitor(self)
        self.dock("Raw CAN monitor", self.can_monitor).hide()
        self.tabifyDockWidget(self.record_dock, self.calibration_dock)
        self.tabifyDockWidget(self.record_dock, self.deployment_dock)
        self.tabifyDockWidget(self.record_dock, self.dbc_dock)
        self.record_dock.raise_()
        self.timer = QTimer(self)
        self.timer.setInterval(125)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.restore_workspace()

    def cleanup(self):
        self.service.close_live()
        self.service.close_stimulation()

    def connect_device(self):
        if self.connecting:
            return
        self.stop_displays()
        self.connection_version += 1
        self.connecting = True
        self.can_monitor.reset()
        self.device = None
        self.model.reset([])
        self.workbench.reset()
        self.connection.setText("Connecting…")
        address, key, expected = self.endpoint_input.text(), self.key.text(), self.expected

        def work():
            self.service.close_stimulation()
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
            self.workbench.reset()
            self.catalog.expandToDepth(0)
            self.catalog.setColumnWidth(0, 175)
            for view in self.registry.views.values():
                view.update_bindings()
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
        self.stop_displays()
        self.connection_version += 1
        self.submit(self.service.close_stimulation, lambda _: None)
        self.device = None
        self.credential = ""
        self.can_monitor.reset()
        self.model.reset([])
        self.workbench.reset()
        for view in self.registry.views.values():
            view.update_bindings()
        self.connection.setText("Disconnected")
        self.summary.setText("No connected device")
        self.properties.clear()
        self.record_state.setText('Recording status unavailable')
        self.record_details.clear()
        self.deployment.clear()
        self.parameter.clear()

    def submit_connected(self, work, done, failed=None):
        version = self.connection_version

        def fenced(callback):
            return lambda result: callback(result) if version == self.connection_version and not self.closing else None

        self.submit(work, fenced(done), fenced(failed or self.report))

    def request(self, command, done, **fields):
        device, key = self.device, self.credential
        if not device:
            self.report(ValueError("Connect to a Virtual ECU first"))
            return
        self.submit_connected(lambda: self.service.request(device, key, command, **fields), done)

    def set_status(self, result):
        health = result["health"]
        values = [f"{name.title()}  {value if isinstance(value, str) else (value.get('quality', 'Available') if value else 'Unavailable')}"
                  for name, value in health.items()]
        self.summary.setText(f"{result['operating']}\n" + "\n".join(values))

    def refresh_status(self):
        self.request("system-status", self.set_status)

    def read_diagnostics(self):
        self.request("diagnostics", lambda samples: show_json(self.diagnostic, samples))

    def read_authored_diagnostics(self):
        self.request("diagnostics", lambda result: show_json(self.diagnostic, result), scope='authored')

    def make_stimulation(self):
        self.stim_points = QLineEdit('[[0, 0]]')
        self.stim_ttl = QSpinBox()
        self.stim_ttl.setRange(1, 60000)
        self.stim_ttl.setSuffix(' ms')
        self.stim_ttl.setValue(1000)
        self.stim_priority = QSpinBox()
        self.stim_priority.setRange(0, 255)
        self.stim_linear = QCheckBox('Linear interpolation for floating-point signals')
        self.stim_result = details()
        return panel(QLabel('Select an override-enabled signal in the Channel Browser'),
                     QLabel('Points as [offset in ns, value] pairs'), self.stim_points,
                     QLabel('Time to live'), self.stim_ttl, QLabel('Priority'), self.stim_priority,
                     self.stim_linear, button('Start stimulation', lambda: self.run_stimulation('stim-start')),
                     button('Stop stimulation', lambda: self.run_stimulation('stim-stop')),
                     button('Read stimulation status', lambda: self.run_stimulation('stim-status')),
                     self.stim_result)

    def run_stimulation(self, operation):
        row, device, key = self.selection(), self.device, self.credential
        if not device or not row or 'override' not in row['capabilities']:
            self.report(ValueError('Connect and select an override-enabled Catalog signal'))
            return
        fields = {'object': row['object_id']}
        if operation == 'stim-start':
            try:
                points = json.loads(self.stim_points.text())
            except ValueError as error:
                self.report(error)
                return
            fields.update(points=points, ttl_ns=self.stim_ttl.value() * 1_000_000,
                          priority=self.stim_priority.value(), linear=self.stim_linear.isChecked())
        self.submit_connected(lambda: self.service.stimulation_request(device, key, operation, **fields),
                              lambda result: show_json(self.stim_result, result))

    def filter_catalog(self, text):
        self.filtered.setFilterFixedString(text)
        if text:
            self.catalog.expandAll()

    def selection(self):
        return self.model.descriptor(self.filtered.mapToSource(self.catalog.currentIndex()))

    def show_properties(self, *_):
        row = self.selection()
        show_json(self.properties, row | {'quality': self.model.quality.get(row['object_id'], 'Unavailable')} if row else {})

    def validate_display_bindings(self, config):
        for identity in config.bindings:
            row = self.model.by_id(identity)
            if row is None or not signal_compatible(row):
                raise ValueError(f'No compatible Catalog signal for {identity}')

    def add_selected_display(self):
        rows = self.selected_catalog_rows()
        if not rows:
            self.report(ValueError('Select compatible Catalog signals first'))
            return
        try:
            kind = self.display_kind.currentText()
            config = DisplayConfig.create(kind, f'{kind} · {rows[0]["name"]}'[:80],
                                          [row['object_id'] for row in rows])
            self.validate_display_bindings(config)
            view = self.create_display(config)
            view.dock.show()
            QTimer.singleShot(0, view, view.start)
        except ValueError as error:
            self.report(error)

    def create_display(self, config):
        if len(self.registry.views) >= MAX_DISPLAYS:
            raise ValueError('Workspace display budget exceeded')
        view = self.registry.create(config)
        dock = self.dock(config.title, view, Qt.BottomDockWidgetArea, key=f'display:{config.id}')
        view.dock = dock
        dock.visibilityChanged.connect(lambda visible: None if visible or self.closing else view.stop())
        view.quality.connect(lambda identity, quality: self.observe_quality(view, identity, quality))
        view.removeRequested.connect(lambda: self.remove_display(config.id))
        view.bindRequested.connect(lambda identities: self.bind_display(view, identities))
        return view

    def bind_display(self, view, identities):
        try:
            config = replace(view.config, bindings=identities)
            self.validate_display_bindings(config)
            view.reconfigure(config)
            view.start()
        except ValueError as error:
            self.report(error)

    def observe_quality(self, display, identity, quality):
        others = (view for view in self.registry.views.values() if view is not display)
        if quality != 'Unavailable' or not any(view.active and identity in view.last for view in others):
            self.model.observe_quality(identity, quality)
            if (row := self.selection()) is not None and row['object_id'] == identity:
                self.show_properties()

    def remove_display(self, identity):
        view = self.registry.remove(identity)
        self.removeDockWidget(view.dock)
        view.dock.deleteLater()

    def stop_displays(self):
        for view in self.registry.views.values():
            view.stop()

    def poll(self):
        if not self.closing:
            for view in self.registry.views.values():
                view.poll()

    def import_legacy_live(self):
        if self.device is None:
            self.report(ValueError('Connect to the intended Catalog before mapping a legacy layout'))
            return
        path, _ = QFileDialog.getOpenFileName(self, 'Open MCU_Sim live layout', filter='Live layout (*.toml)')
        if not path:
            return
        mapping_path, _ = QFileDialog.getOpenFileName(self, 'Open legacy channel to Catalog UUID map', filter='Mapping (*.json)')
        if not mapping_path:
            return
        try:
            name, displays = migrate_live_layout(read_layout_file(path), json.loads(read_layout_file(mapping_path)))
            self.validate_legacy_displays(displays)
        except (OSError, ValueError) as error:
            self.report(error)
            return
        if QMessageBox.question(self, 'Import inactive displays',
                                f'Load {len(displays)} displays from {name}? Existing live displays will close. '
                                'The legacy grid supplies dock order. Start subscriptions after reviewing the bindings.') == QMessageBox.Yes:
            self.install_workspace_displays([entry.config for entry in displays])
            self.statusBar().showMessage(f'Imported {name} · save as a named workspace profile')

    def validate_legacy_displays(self, displays):
        for entry in displays:
            self.validate_display_bindings(entry.config)
            row = self.model.by_id(entry.config.bindings[0])
            if entry.unit and entry.unit != row['unit']:
                raise ValueError(f"Legacy unit {entry.unit} differs from Catalog unit {row['unit']} for {entry.config.title}")

    def workspace_displays(self):
        return tuple(view.config for view in self.registry.views.values())

    def install_workspace_displays(self, displays):
        for identity in tuple(self.registry.views):
            self.remove_display(identity)
        for config in displays:
            self.create_display(config)

    def record_start(self):
        self.request("record-start", self.set_recording, name=self.recording_name.text())

    def selected_catalog_rows(self):
        return [row for index in self.catalog.selectionModel().selectedRows()
                if (row := self.model.descriptor(self.filtered.mapToSource(index))) is not None]

    def record_selected(self):
        # Snapshot the selection once. Workspace edits and display leases are
        # independent of the installed device-owned Logging Table.
        rows = self.selected_catalog_rows()
        if not rows or any(row['kind'] != 'signal' or 'loggable' not in row['capabilities'] for row in rows):
            self.report(ValueError("Select recordable Catalog signals first"))
            return
        interval = self.record_interval.value() * 1_000_000
        table = {'schema': 1, 'generation': 1, 'selections': [
            {'object_id': row['object_id'], 'mode': 'periodic', 'interval_ns': interval}
            for row in rows]}
        self.request("record-start", self.set_recording, name=self.recording_name.text(), logging_table=table)

    def record_stop(self):
        self.request("record-stop", self.set_recording)

    def record_status(self):
        self.request("record-status", self.set_recording)

    def set_recording(self, result):
        self.record_state.setText(result["status"])
        show_json(self.record_details, {key: value for key, value in result.items() if key != "status"})

    def make_dbc_manager(self):
        self.dbc_path = QLineEdit()
        self.dbc_path.setPlaceholderText('Project DBC path')
        self.dbc_bus = QComboBox()
        self.dbc_bus.addItems(['0', '1', '2', '3'])
        self.dbc_direction = QComboBox()
        self.dbc_direction.addItems(['RX', 'TX'])
        self.dbc_message = QLineEdit()
        self.dbc_message.setPlaceholderText('DBC message name')
        self.dbc_signal = QLineEdit()
        self.dbc_signal.setPlaceholderText('DBC signal name')
        self.dbc_fd = QCheckBox('CAN FD for TX')
        self.dbc_brs = QCheckBox('Bit-rate switching for TX')
        self.tx_name = QLineEdit()
        self.tx_name.setPlaceholderText('TX binding name')
        self.tx_task = QSpinBox()
        self.tx_task.setRange(1, 65535)
        self.tx_task.setValue(9)
        self.tx_routes = QComboBox()
        self.tx_routes.activated.connect(self.select_tx_route)
        self.dbc_result = details()
        return self.dock('DBC Manager', panel(self.dbc_path, button('Open project DBC…', self.choose_dbc),
                         QLabel('Bus / direction'), self.dbc_bus, self.dbc_direction, self.dbc_message,
                         self.dbc_signal, self.dbc_fd, self.dbc_brs,
                         button('Validate route draft', self.validate_dbc), QLabel('Project TX routes'),
                         self.tx_routes, self.tx_name, QLabel('Owning task ID'), self.tx_task,
                         button('Add or update TX route', self.edit_tx_route),
                         button('Remove selected TX route', self.remove_tx_route),
                         button('Validate project restbus profile', self.validate_restbus), self.dbc_result))

    def choose_dbc(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open project DBC', filter='DBC (*.dbc)')
        if path:
            self.dbc_path.setText(path)

    def validate_dbc(self):
        args = (self.dbc_path.text(), self.dbc_bus.currentIndex(), self.dbc_message.text().strip(),
                self.dbc_signal.text().strip(), self.dbc_direction.currentText())
        self.dbc_result.clear()

        def display(result):
            show_json(self.dbc_result, result)
            self.statusBar().showMessage(result['status'])

        fd, brs = self.dbc_fd.isChecked(), self.dbc_brs.isChecked()

        def validate():
            if args[4] == 'RX':
                return preview_route(*args)
            return preview_tx_route(*args[:3], fd=fd, brs=brs) | {
                'status': 'Validated TX draft. Trusted split Host task and bus admission required.'}

        self.submit(validate, display)

    def refresh_tx_routes(self):
        try:
            routes = json.loads(self.project_editor.toPlainText()).get('tx', [])
        except (ValueError, AttributeError):
            routes = []
        self.tx_routes.clear()
        if isinstance(routes, list):
            for entry in routes:
                if isinstance(entry, dict) and isinstance(entry.get('name'), str):
                    self.tx_routes.addItem(entry['name'], entry)

    def select_tx_route(self, row):
        entry = self.tx_routes.itemData(row)
        if not entry or self.project_path is None:
            return
        try:
            self.dbc_path.setText(str(self.project_path.parent / entry['dbc']))
            self.dbc_bus.setCurrentIndex(entry['bus'])
            self.dbc_direction.setCurrentText('TX')
            self.dbc_message.setText(entry['message'])
            self.dbc_fd.setChecked(entry['fd'])
            self.dbc_brs.setChecked(entry['brs'])
            self.tx_name.setText(entry['name'])
            self.tx_task.setValue(entry['task'])
        except (TypeError, KeyError) as error:
            self.report(error)

    def edit_tx_route(self):
        from engineering.sysadmin.tx_profile import compile_routes

        path = self.project_path
        if path is None or self.dbc_direction.currentText() != 'TX':
            self.report(ValueError('Open a project and select the TX direction first'))
            return
        original = self.project_editor.toPlainText()
        source = Path(self.dbc_path.text())
        fields = {'name': self.tx_name.text().strip(), 'task': self.tx_task.value(),
                  'bus': self.dbc_bus.currentIndex(), 'message': self.dbc_message.text().strip(),
                  'fd': self.dbc_fd.isChecked(), 'brs': self.dbc_brs.isChecked()}

        def validate():
            spec = json.loads(original)
            if not isinstance(spec, dict):
                raise ValueError('Project requires a JSON object')
            root = path.parent.resolve()
            dbc = (root / source).resolve().relative_to(root).as_posix()
            routes = spec.get('tx', [])
            if not isinstance(routes, list) or not all(isinstance(item, dict) for item in routes):
                raise ValueError('Project TX declarations must be a list of routes')
            routes = [item for item in routes if item.get('name') != fields['name']] + [fields | {'dbc': dbc}]
            tasks = {9: (spec['core'], spec['period_ns'])}
            for index, app in enumerate(spec.get('applications', ()), 10):
                tasks[index] = app['core'], app['period_ns']
            for row in spec.get('tasks', ()):
                tasks[row['id']] = tasks[9 + row['application']][0], row['period_ns']
            compiled = compile_routes(routes, root, tasks)
            return spec | {'tx': routes}, compiled[-1]

        def applied(result):
            if self.project_path == path and self.project_editor.toPlainText() == original:
                spec, route = result
                self.project_result = None
                self.project_editor.setPlainText(json.dumps(spec, indent=2) + "\n")
                show_json(self.dbc_result, route)
                self.statusBar().showMessage('TX route validated. Save the project to keep the change.')

        self.submit(validate, applied)

    def remove_tx_route(self):
        selected = self.tx_routes.currentData()
        if not selected or self.project_path is None:
            return
        try:
            spec = json.loads(self.project_editor.toPlainText())
            spec['tx'] = [item for item in spec.get('tx', []) if item['name'] != selected['name']]
        except (ValueError, TypeError, KeyError, AttributeError) as error:
            self.report(error)
            return
        self.project_result = None
        self.project_editor.setPlainText(json.dumps(spec, indent=2) + "\n")

    def validate_restbus(self):
        from engineering.sysadmin.restbus_profile import compile_profile

        path, text = self.project_path, self.project_editor.toPlainText()
        if path is None:
            self.report(ValueError('Open a project and edit its restbus route list first'))
            return

        def validate():
            profile = compile_profile(json.loads(text)['restbus'], path.parent)
            return [{'owner': row.route.owner, 'bus': row.route.bus, 'identifier': row.route.codec.identifier,
                     'period_ns': row.route.interval_ns, 'start_ns': row.start_ns} for row in profile]

        def display(result):
            if self.project_path == path and self.project_editor.toPlainText() == text:
                show_json(self.dbc_result, result)
                self.statusBar().showMessage('Restbus profile validated for trusted Host SIL.')

        self.submit(validate, display)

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
        self.submit_connected(lambda: self.service.apply_calibration(device, key, kind=kind, object_id=row["object_id"],
                                                                     coordinates=coordinates, value=value),
                              self.calibration_outcome)

    def rollback_calibration(self):
        device, key, revision = self.device, self.credential, self.rollback_revision.text().strip()
        if not device or not revision:
            self.report(ValueError("Connect and enter a previously active revision"))
            return
        self.submit_connected(lambda: self.service.apply_calibration(device, key, kind="rollback", revision=revision),
                              self.calibration_outcome)

    def calibration_outcome(self, result):
        self.calibration_result.setText(f"{result[0]} · Revision {result[1]}")

    def new_project(self):
        directory = QFileDialog.getExistingDirectory(self, "Choose an empty project directory")
        if directory:
            self.submit(lambda: project.create(directory), self.load_project)

    def open_project(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose project.json", filter="JSON (*.json)")
        if path:
            self.load_project(Path(path))

    def load_project(self, path):
        def loaded(text):
            self.project_path = path
            self.project_result = None
            self.project_editor.setPlainText(text)
            self.statusBar().showMessage(str(path))

        self.submit(path.read_text, loaded)

    def choose_project_dbc(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select a DBC source", filter="DBC (*.dbc)")
        if path:
            try:
                spec = json.loads(self.project_editor.toPlainText())
                spec['dbc'] = path
                self.project_editor.setPlainText(json.dumps(spec, indent=2) + "\n")
            except (TypeError, ValueError) as error:
                self.report(error)

    def save_project(self):
        path, text = self.project_path, self.project_editor.toPlainText()
        if path is None:
            self.report(ValueError("Open or create a project first"))
            return

        def save():
            json.loads(text)
            path.write_text(text)

        self.submit(save, lambda _: self.statusBar().showMessage("Project saved"))

    def save_project_workspace(self):
        project_path = self.project_path
        if project_path is None:
            self.report(ValueError("Open or create a project first"))
            return
        try:
            profile = self.workspace(project_path.stem)
            if self.device is not None:
                profile = replace(profile, calibration=self.workbench.preferences(self.device.catalog_hash))
        except ValueError as error:
            self.report(error)
            return
        path = project_path.with_suffix('.sysadmin.json')
        self.submit(lambda: save_workspace(path, profile),
                    lambda _: self.statusBar().showMessage(f'Saved project workspace · {path.name}'))

    def restore_project_workspace(self):
        project_path = self.project_path
        if project_path is None:
            self.report(ValueError("Open or create a project first"))
            return
        version = self.connection_version

        def loaded(profile):
            if self.project_path != project_path or self.connection_version != version:
                return
            try:
                for display in profile.displays:
                    self.validate_display_bindings(display)
                prefs = profile.calibration
                if prefs is not None:
                    if self.device is None or prefs.catalog_sha256 != self.device.catalog_hash:
                        raise ValueError('Calibration workspace requires the saved Catalog revision')
                    if self.workbench.busy or self.workbench.uncertain or self.workbench.drafts:
                        raise ValueError('Resolve the pending Calibration edit before restoring preferences')
                    if prefs.object_id is not None:
                        parameter = self.model.by_id(prefs.object_id)
                        if not parameter or parameter['kind'] not in {'parameter', 'curve', 'map'}:
                            raise ValueError('Saved Calibration object is unavailable')
                self.apply_workspace(profile)
                if prefs is not None:
                    self.workbench.restore_preferences(prefs)
            except ValueError as error:
                self.report(error)

        self.submit(lambda: load_workspace(project_path.with_suffix('.sysadmin.json')), loaded)

    def build_project(self, *, distributed=False):
        if self.project_path is None:
            self.report(ValueError("Open or create a project first"))
            return
        path, text = self.project_path, self.project_editor.toPlainText()

        def run():
            if path.read_text() != text:
                raise ValueError("Save the project before building")
            if distributed:
                placement = project.build(path, plan_only=True, distributed_plan=True)
                return project.build(path, placement_plan=placement['plan'])
            return project.build(path)

        def built(result):
            if self.project_path == path:
                self.project_result = result
                show_json(self.project_report, result)

        self.submit(run, built, lambda error: self.project_report.setPlainText(str(error)))

    def smoke_project(self):
        if not self.project_result:
            self.report(ValueError("Build a Host bundle first"))
            return
        value, accepted = QInputDialog.getText(self, "Run trusted local application", "Eight CAN payload bytes in hexadecimal")
        if accepted:
            executable = self.project_result["executable"]
            self.submit(lambda: project.smoke(executable, value),
                        lambda output: show_json(self.project_report, {"payload": value, "native_output": output}))

    def make_deployment(self):
        self.manifest = QLineEdit()
        self.manifest.setPlaceholderText("Path to admitted deployment manifest")
        self.deployment = details()
        actions = QHBoxLayout()
        for op in ("status", "stage", "validate", "activate", "rollback"):
            actions.addWidget(button(op.title(), lambda _, action=op: self.deploy(action)))
        commands = QWidget()
        commands.setLayout(actions)
        return self.dock("Deployment", panel(self.manifest, button("Select project/variant manifest…", self.choose_manifest),
                                             button("Compare with device", self.review_deployment), commands,
                                             button("Stage and validate bundle", self.stage_project_bundle),
                                             button("Pull active bundle…", self.pull_deployment),
                                             button("Upload component…", self.upload), self.deployment))

    def choose_manifest(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Select deployment manifest', filter='JSON (*.json)')
        if path:
            self.manifest.setText(path)
            self.review_deployment()

    def review_deployment(self):
        device, key, path = self.device, self.credential, self.manifest.text()
        if not device or not path or 'prelinked-deployment' not in device.capabilities:
            self.report(ValueError('Connect to a deployment owner and choose a manifest'))
            return
        self.submit_connected(lambda: self.service.review_deployment(device, key, path),
                              lambda result: show_json(self.deployment, result))

    def pull_deployment(self):
        device, key = self.device, self.credential
        if not device or "prelinked-deployment" not in device.capabilities:
            self.report(ValueError("Deployment capability unavailable for this connection"))
            return
        directory = QFileDialog.getExistingDirectory(self, "Select parent for a new deployment copy")
        if directory:
            self.submit_connected(lambda: self.service.pull_deployment(device, key, directory),
                                  lambda result: show_json(self.deployment, result))

    def stage_project_bundle(self):
        device, key, manifest = self.device, self.credential, self.manifest.text()
        if not device or not manifest or not {"prelinked-deployment", "authored-project-staging"}.intersection(
                device.capabilities):
            self.report(ValueError("Connect to a deployment owner and choose a manifest"))
            return
        self.submit_connected(lambda: self.service.stage_project_bundle(device, key, manifest),
                              lambda result: show_json(self.deployment, result))

    def deploy(self, operation):
        device, key, manifest = self.device, self.credential, self.manifest.text()
        if not device or "prelinked-deployment" not in device.capabilities:
            self.report(ValueError("Deployment capability unavailable for this connection"))
            return
        if operation in {"activate", "rollback"} and QMessageBox.question(
                self, "Deployment", f"{operation.title()} the selected manifest?") != QMessageBox.Yes:
            return
        self.submit_connected(lambda: self.service.deploy(device, key, operation, manifest),
                              lambda value: show_json(self.deployment, value))

    def upload(self):
        device, key, manifest = self.device, self.credential, self.manifest.text()
        if not device or "prelinked-deployment" not in device.capabilities:
            self.report(ValueError("Deployment capability unavailable for this connection"))
            return
        artifact, _ = QFileDialog.getOpenFileName(self, "Select admitted component")
        if artifact:
            self.submit_connected(lambda: self.service.upload(device, key, manifest, artifact),
                                  lambda value: show_json(self.deployment, value))
