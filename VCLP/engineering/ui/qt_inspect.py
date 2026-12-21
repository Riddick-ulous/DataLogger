"""SysInspect workspace for verified MDF and explicitly selected live sources."""

import json
from pathlib import Path

from services.session.library import discover
from engineering.sysinspect.session_recording import SessionRecording, clock_identity

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QShortcut
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDockWidget, QFileDialog,
                               QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QScrollArea,
                               QVBoxLayout)

from engineering.sysinspect.export import export_csv
from engineering.sysinspect.download import download
from engineering.sysinspect.offline import analyse_range, channels, display_series, inspect_cursor
from engineering.sysinspect.sources import LiveRecording
from engineering.ui.catalog_browser import signal_compatible
from engineering.ui.chart_format import Axis
from engineering.ui.desktop_services import DesktopServices, endpoint, identity
from engineering.ui.qt_desktop import button, panel
from engineering.ui.qt_shell import Shell, Trace, heading
from engineering.ui.time_window import TimeWindow, format_number


TRACE_LIMIT = 16


def channel_label(channel):
    return f'{channel.name}  ·  {channel.group}:{channel.index}'


class LiveChannelPicker(QDialog):
    def __init__(self, rows, parent):
        super().__init__(parent)
        self.setWindowTitle('Choose live Catalog channels')
        self.channels = QListWidget()
        self.channels.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        for row in sorted(filter(signal_compatible, rows), key=lambda row: row['name'].casefold()):
            item = QListWidgetItem(f"{row['name']} · {row['unit']}", self.channels)
            item.setData(Qt.ItemDataRole.UserRole, row['object_id'])
        search = QLineEdit()
        search.setPlaceholderText('Filter live channels')
        search.textChanged.connect(self.filter_channels)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        start = buttons.button(QDialogButtonBox.StandardButton.Ok)
        start.setText('Start live stream')
        start.setEnabled(False)
        self.channels.itemSelectionChanged.connect(
            lambda: start.setEnabled(bool(self.channels.selectedItems())))
        layout = QVBoxLayout(self)
        for widget in (search, self.channels, buttons):
            layout.addWidget(widget)

    def filter_channels(self, text):
        for index in range(self.channels.count()):
            item = self.channels.item(index)
            item.setHidden(text.casefold() not in item.text().casefold())

    def selected_ids(self):
        return [item.data(Qt.ItemDataRole.UserRole) for item in self.channels.selectedItems()]


class SysInspect(Shell):
    def __init__(self, *, address='127.0.0.1:7500', layout=None):
        super().__init__('SysInspect', layout=layout)
        self.path = None
        self.local_path = None
        self.live = None
        self.live_config = None
        self.mode = 'Local'
        self.open_generation = 0
        self.busy = False
        self.queued_query = None
        self.channels = []
        self.views = {}
        self.pins = {}
        self.description = QLabel('Open an MDF recording')
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.selector = QListWidget()
        self.selector.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.source_mode = QComboBox()
        self.source_mode.addItems(['Local', 'Live'])
        self.source_mode.currentTextChanged.connect(self.switch_source)
        QShortcut('T', self, activated=lambda: self.source_mode.setCurrentIndex(1 - self.source_mode.currentIndex()))
        self.timer = QTimer(self, interval=125)
        self.timer.timeout.connect(self.poll_live)
        self.timer.start()
        self.start = QLineEdit('0')
        self.end = QLineEdit('60')
        self.linked = QCheckBox('Link trace time windows')
        self.linked.setChecked(True)
        self.linked.toggled.connect(self.synchronize)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.setCentralWidget(panel(heading('SysInspect'), self.description, self.scroll))
        browser = self.dock('Session browser', panel(button('Open MDF…', self.choose), button('Browse sessions…', self.browse_sessions), self.source_mode, QLabel('Channels'),
                            self.selector, QLabel('Start / end (s)'), self.start, self.end, self.linked,
                            button('Display selection', self.plot), button('Pin selected display', self.pin_selected), button('Live stream descriptor', self.live_descriptor)), Qt.DockWidgetArea.LeftDockWidgetArea)
        browser.setMinimumWidth(230)
        self.add_remote_browser(address)
        self.statistics = QPlainTextEdit()
        self.statistics.setReadOnly(True)
        self.cursor_values = QPlainTextEdit()
        self.cursor_values.setReadOnly(True)
        self.dock('Analysis', panel(button('Analyse full resolution', self.analyse),
                                   button('Session events and revisions', self.session_history),
                                   button('Export full-resolution CSV…', self.export_selected), QLabel('Range statistics'),
                                   self.statistics, QLabel('Observed cursor samples'), self.cursor_values))
        self.axis_target = QComboBox()
        self.y_min, self.y_max, self.y_reference = QLineEdit(), QLineEdit(), QLineEdit()
        self.y_min.setPlaceholderText('Y minimum (auto if blank)')
        self.y_max.setPlaceholderText('Y maximum (auto if blank)')
        self.y_reference.setPlaceholderText('Reference value (optional)')
        self.axis_target.currentIndexChanged.connect(self.read_axis)
        self.dock('Y axis', panel(self.axis_target, self.y_min, self.y_max, self.y_reference,
                                 button('Apply Y axis', self.apply_axis)), Qt.DockWidgetArea.LeftDockWidgetArea)
        self.restore_workspace()

    def add_remote_browser(self, address):
        # Preserve the legacy SysInspector lap picker, destination and local
        # open flow (SoftwareV2/sysinspect/tools, d55b912). Session UUIDs and
        # the verified transfer service are authoritative for VCLP.
        self.remote_service = DesktopServices()
        self.remote_device = None
        self.remote_rows = []
        self.remote_epoch = 0
        self.remote_busy = False
        self.transfer_pool = self.worker_pool()
        self.remote_address = QLineEdit(address)
        self.remote_address.setPlaceholderText('Engineering endpoint')
        self.remote_key = QLineEdit()
        self.remote_key.setPlaceholderText('Engineering credential')
        self.remote_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.remote_list = QListWidget()
        self.remote_refresh = button('Refresh sessions', self.refresh_remote)
        self.remote_download = button('Download and open…', self.download_remote)
        self.remote_live = button('Choose live channels…', self.choose_live_channels)
        self.remote_download.setEnabled(False)
        self.remote_address.textChanged.connect(self.invalidate_remote)
        self.remote_key.textChanged.connect(self.invalidate_remote)
        self.remote_list.currentRowChanged.connect(self.update_remote_action)
        self.dock('Device recordings', panel(self.remote_address, self.remote_key,
                                             self.remote_live, self.remote_refresh,
                                             self.remote_list, self.remote_download))

    def invalidate_remote(self):
        self.remote_epoch += 1
        self.remote_device = None
        self.remote_rows = []
        self.remote_list.clear()
        self.update_remote_action()

    def remote_selection(self):
        index = self.remote_list.currentRow()
        if self.remote_device is not None and 0 <= index < len(self.remote_rows):
            row = self.remote_rows[index]
            if row['identity'] and not row.get('error') and row['status'] in {'COMPLETE', 'INCOMPLETE'}:
                return row
        return None

    def update_remote_action(self):
        self.remote_refresh.setEnabled(not self.remote_busy)
        self.remote_live.setEnabled(not self.remote_busy)
        self.remote_download.setEnabled(not self.remote_busy and self.remote_selection() is not None)

    def remote_request(self, work, show, *, pool=None):
        epoch = self.remote_epoch
        self.remote_busy = True
        self.update_remote_action()

        def finish(callback, result):
            self.remote_busy = False
            self.update_remote_action()
            if not self.closing and epoch == self.remote_epoch:
                callback(result)

        self.submit(work, lambda result: finish(show, result), lambda error: finish(self.report, error), pool=pool)

    def refresh_remote(self):
        if self.remote_busy or self.closing:
            return
        self.invalidate_remote()
        address, key = self.remote_address.text(), self.remote_key.text()

        def list_sessions():
            device = self.remote_service.identify(endpoint(address))
            return device, self.remote_service.request(device, key, 'session-list')

        def listed(result):
            self.remote_device, self.remote_rows = result
            for row in self.remote_rows:
                self.remote_list.addItem(f"{row['name']} · {row['error'] or row['status']}")
                self.remote_list.item(self.remote_list.count() - 1).setToolTip(row['identity'] or '')
            self.statusBar().showMessage(f'{len(self.remote_rows)} device recordings')
            self.update_remote_action()

        self.remote_request(list_sessions, listed)

    def choose_live_channels(self):
        if self.remote_busy or self.closing:
            return
        if self.live is not None:
            self.report(ValueError('Switch to Local and release pinned Live displays before replacing the stream'))
            return
        address, key = self.remote_address.text(), self.remote_key.text()
        source_generation = self.open_generation

        def catalog():
            device = self.remote_service.identify(endpoint(address))
            return device, self.remote_service.request(device, key, 'catalog')

        def choose(result):
            device, rows = result
            picker = LiveChannelPicker(rows, self)
            try:
                if picker.exec() != QDialog.DialogCode.Accepted:
                    return
                objects = picker.selected_ids()
            finally:
                picker.deleteLater()
            if self.closing or source_generation != self.open_generation:
                return
            options = (self.live_config[3] if self.live_config else
                       {'group': '239.42.10.13', 'interface': '127.0.0.1', 'port': 7501})
            self.configure_live(device.endpoint, key, objects, **(options | {'expected': identity(device)}))
            if self.mode == 'Live':
                self.load_source(None)
            else:
                self.source_mode.setCurrentText('Live')

        self.remote_request(catalog, choose)

    def download_remote(self):
        if self.remote_busy or self.closing or (session := self.remote_selection()) is None:
            return
        directory = QFileDialog.getExistingDirectory(self, 'Choose an empty or matching session directory')
        if not directory:
            return
        path = Path(directory)
        device, key, current_source = self.remote_device, self.remote_key.text(), self.open_generation

        def fetch():
            with self.remote_service.connect(device, key) as client:
                download(client, session, path)

        def downloaded(_):
            if current_source == self.open_generation:
                self.open_recording(path)
            self.statusBar().showMessage(f'Verified download · {path}')

        self.statusBar().showMessage(f"Downloading {session['name']}…")
        self.remote_request(fetch, downloaded, pool=self.transfer_pool)

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open MDF recording', filter='MDF4 (*.mf4)')
        if path:
            self.open_recording(path)

    def browse_sessions(self):
        path = QFileDialog.getExistingDirectory(self, 'Choose session library')
        if not path:
            return

        def show(entries):
            choices = {f"{entry.name} · {session.status if session else error}": (entry, session)
                       for entry, session, error in entries}
            if not choices:
                self.statusBar().showMessage('No session directories found')
                return
            selected, ok = QInputDialog.getItem(self, 'Session library', 'Session', list(choices), editable=False)
            if ok:
                entry, session = choices[selected]
                if session is None:
                    self.report(ValueError(selected))
                else:
                    self.open_recording(entry)

        self.submit(lambda: tuple(discover(path)), show)

    def configure_live(self, address, key, objects, **options):
        self.live_config = (address, key, objects, options)
        if not self.remote_key.text():
            self.remote_address.setText(':'.join(map(str, address)))
            self.remote_key.setText(key)

    def cleanup(self):
        if self.live is not None:
            self.live.close()
            self.live = None

    def poll_live(self):
        live = self.live
        if live is None or self.path is None or self.busy or self.closing:
            return
        selected = {channel: trace.window for channel, trace in self.views.items()} if self.path is live else {}
        pins = [(trace, channel, trace.window) for trace, (source, channel, _) in self.pins.items() if source is live]

        def work():
            live.poll()
            return [(channel, display_series(live, channel, window.lower, window.upper), window)
                    for channel, window in selected.items()], [
                        (trace, display_series(live, channel, window.lower, window.upper), window)
                        for trace, channel, window in pins]

        def redraw(result):
            current, pinned = result
            for channel, (unit, points), window in current:
                if channel in self.views:
                    self.views[channel].series(points, unit, window)
            for trace, (unit, points), window in pinned:
                if trace in self.pins:
                    trace.series(points, unit, window)

        self.query(work, redraw, fail_closed=True)

    def live_descriptor(self):
        if self.live is None:
            self.report(ValueError('Start a live profile to obtain its descriptor'))
            return
        self.statistics.setPlainText(json.dumps(self.live.relay.descriptor, indent=2))

    def session_history(self):
        if not isinstance(self.path, SessionRecording):
            self.report(ValueError('Open a verified session to inspect its history'))
            return
        from itertools import islice
        from core.diagnostics.events import RECORD
        source = self.path

        def work():
            lines = [f'{source.name} · {source.session.identity}']
            if source.session.metadata:
                lines.append(json.dumps(source.session.metadata, indent=2))
            if source.unavailable:
                lines.append(f'{len(source.unavailable)} channels withheld because segment timing is ambiguous')
            for reason, entries in source.session.scan.items():
                if reason != 'complete' and entries:
                    lines.append(f'{reason}: {len(entries)}')
            for segment, name, payload in islice(source.event_records(), 128):
                _, _, kind, _, _, generation, epoch, first, sequence, _, domain, *_ = RECORD.unpack(payload)
                lines.append(f'{segment} · {name} · event {kind}/{sequence} · {first} ns · gen {generation} · domain {domain}/{epoch}')
            for segment, _, _, _, _, _, _, first, _, digest, dataset in islice(source.dataset_revisions(), 128):
                lines.append(f"{segment} · {first} ns · dataset {digest} · Catalog {dataset['catalog_sha256']}")
            for record in islice(source.lookup_records(), 128):
                lines.append(json.dumps(record))
            return '\n'.join(lines)

        self.query(work, self.statistics.setPlainText)

    def export_selected(self):
        selected = self.selected() if isinstance(self.path, (Path, SessionRecording)) else []
        if not selected or len(selected) > TRACE_LIMIT:
            self.report(ValueError('Select up to sixteen recorded scalar channels'))
            return
        try:
            window = self.window()
        except ValueError as error:
            self.report(error)
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Export full-resolution observations', filter='CSV (*.csv)')
        if path:
            source = self.path
            self.query(lambda: export_csv(source, selected, window, path),
                       lambda count: self.statusBar().showMessage(f'Exported {count} observations'))

    def pin_selected(self):
        selected = self.selected() if self.path is not None else []
        if len(selected) != 1 or len(self.pins) >= 8:
            self.report(ValueError('Select one channel to pin, with up to eight pinned displays'))
            return
        source, channel = self.path, selected[0]
        try:
            window = self.window()
        except ValueError as error:
            self.report(error)
            return
        trace = Trace()
        trace.window = window
        dock = self.dock(f'{self.mode} · {channel.name}', panel(trace, button('Release display', lambda: self.release_pin(trace))))
        dock.setFeatures(dock.features() & ~QDockWidget.DockWidgetFeature.DockWidgetClosable)
        self.pins[trace] = (source, channel, dock)
        trace.windowChanged.connect(lambda span: self.render_pin(trace, span))
        self.render_pin(trace, window)
        dock.show()

    def render_pin(self, trace, window):
        source, channel, _ = self.pins[trace]

        def draw(series):
            if trace in self.pins:
                unit, points = series
                trace.series(points, unit, window)

        self.submit(lambda: display_series(source, channel, window.lower, window.upper), draw)

    def release_pin(self, trace):
        source, _, dock = self.pins.pop(trace)
        self.removeDockWidget(dock)
        dock.deleteLater()
        if source is self.live and self.mode != 'Live' and not any(item[0] is source for item in self.pins.values()):
            self.submit(self.cleanup)

    def switch_source(self, mode):
        self.mode = mode
        if mode == 'Local':
            self.load_source(self.local_path)
        else:
            self.load_source(None)

    def open_recording(self, path):
        self.local_path = Path(path)
        if self.mode == 'Live':
            self.source_mode.setCurrentText('Local')
        else:
            self.load_source(self.local_path)

    def load_source(self, path):
        mode, configuration = self.mode, self.live_config
        keep_live = any(isinstance(item[0], LiveRecording) for item in self.pins.values())
        self.open_generation += 1
        generation = self.open_generation
        self.path = None
        self.selector.clear()
        self.axis_target.clear()
        self.views = {}
        self.scroll.setWidget(panel(QLabel('Loading recording…')))
        self.statistics.clear()
        self.cursor_values.clear()

        def loaded(result):
            source, rows = result
            if generation != self.open_generation:
                return
            self.path, self.channels = source, rows
            self.selector.addItems([channel_label(item) for item in rows])
            derived = next((index for index, item in enumerate(rows) if item.name == 'Derived'), 0)
            if rows:
                self.selector.setCurrentRow(derived)
            self.description.setText(f"{source.name if source else mode + ' source unavailable'} · {len(rows)} channels")
            self.scroll.setWidget(panel(QLabel('Select channels and display a time range')))

        def failed(error):
            if generation == self.open_generation:
                self.scroll.setWidget(panel(QLabel('Recording unavailable')))
                self.report(error)

        def load():
            if mode == 'Live' and self.live is not None:
                return self.live, channels(self.live)
            if mode == 'Local' and not keep_live:
                self.cleanup()
            if mode == 'Live':
                if configuration is None:
                    return None, []
                address, key, objects, options = configuration
                self.live = LiveRecording(address, key, objects, **options)
                return self.live, channels(self.live)
            if path is None:
                return None, []
            source = SessionRecording(path) if path.is_dir() else path
            return source, channels(source)

        self.submit(load, loaded, failed)

    def selected(self):
        return [self.channels[index.row()] for index in self.selector.selectedIndexes()]

    def window(self):
        return TimeWindow.parse(self.start.text(), self.end.text())

    def query(self, work, show, *, fail_closed=False):
        generation = self.open_generation
        if self.busy:
            # One foreground request may wait behind the live poll. A
            # newer request replaces it, and changing source discards it.
            self.queued_query = (generation, work, show, fail_closed)
            self.statusBar().showMessage('MDF query queued')
            return
        self.busy = True

        def next_query():
            self.busy = False
            queued, self.queued_query = self.queued_query, None
            if queued and queued[0] == self.open_generation and not self.closing:
                _, queued_work, queued_show, queued_fail_closed = queued
                self.query(queued_work, queued_show, fail_closed=queued_fail_closed)

        def done(result):
            try:
                if generation == self.open_generation:
                    show(result)
            finally:
                next_query()

        def failed(error):
            try:
                if generation == self.open_generation:
                    if fail_closed:
                        self.queued_query = None
                        if self.mode == 'Live':
                            self.path = None
                            self.views.clear()
                            self.selector.clear()
                            self.axis_target.clear()
                            self.scroll.setWidget(panel(QLabel('Live source unavailable')))
                        for trace, (source, _, _) in self.pins.items():
                            if isinstance(source, LiveRecording):
                                trace.series([], '', trace.window)
                        self.submit(self.cleanup)
                    self.report(error)
            finally:
                next_query()

        self.submit(work, done, failed)

    def plot(self):
        if not self.path or not (selected := self.selected()):
            return
        if len(selected) > TRACE_LIMIT:
            self.report(ValueError(f'Choose up to {TRACE_LIMIT} traces per workspace view'))
            return
        try:
            window = self.window()
        except (ValueError, ZeroDivisionError) as error:
            self.report(error)
            return
        self.render(selected, window, replace=True)

    def render(self, selected, window, *, replace=False):
        path = self.path
        windows = {channel: window if window is not None else self.views[channel].window for channel in selected}

        def work():
            return {channel: display_series(path, channel, span.lower, span.upper)
                    for channel, span in windows.items()}

        def draw(series):
            if replace:
                axes = {channel: view.axis for channel, view in self.views.items()}
                self.views = {channel: self.make_trace(channel, axes.get(channel)) for channel in selected}
                tracks = []
                for channel, trace in self.views.items():
                    caption = QLabel(channel_label(channel))
                    caption.setTextFormat(Qt.TextFormat.PlainText)
                    tracks.append(panel(caption, trace))
                self.scroll.setWidget(panel(*tracks))
                self.axis_target.clear()
                for channel in selected:
                    self.axis_target.addItem(channel_label(channel), channel)
            for channel, (unit, points) in series.items():
                self.views[channel].series(points, unit, windows[channel])

        self.query(work, draw)

    def make_trace(self, channel, axis):
        trace = Trace()
        if axis is not None:
            trace.axis = axis
        trace.setToolTip('Wheel: zoom · Right drag: pan · Click: cursor · Left drag: range statistics')
        trace.windowChanged.connect(lambda window: self.change_window(channel, window))
        trace.cursorRequested.connect(lambda stamp: self.cursor(channel, stamp))
        trace.rangeSelected.connect(lambda window: self.analyse_selection(channel, window))
        return trace

    def linked_channels(self, channel):
        if not self.linked.isChecked():
            return (channel,)
        if isinstance(self.path, Path):
            return tuple(self.views)
        clock = self.path.clock if isinstance(self.path, LiveRecording) else clock_identity
        return tuple(candidate for candidate in self.views if candidate == channel or (
            clock(channel) is not None and clock(candidate) == clock(channel)))

    def change_window(self, channel, window):
        selected = self.linked_channels(channel)
        self.render(selected, window)

    def synchronize(self, linked):
        if linked and self.views:
            channel = next(iter(self.views))
            selected = self.linked_channels(channel)
            reference = self.views[channel].window
            if any(self.views[item].window != reference for item in selected):
                self.render(selected, reference)

    def read_axis(self):
        channel = self.axis_target.currentData()
        if channel in self.views:
            axis = self.views[channel].axis
            for box, value in zip((self.y_min, self.y_max, self.y_reference), (axis.lower, axis.upper, axis.reference)):
                box.setText('' if value is None else str(value))

    def apply_axis(self):
        channel = self.axis_target.currentData()
        if channel not in self.views:
            return
        try:
            axis = Axis.parse(self.y_min.text(), self.y_max.text(), self.y_reference.text())
        except (ValueError, ZeroDivisionError) as error:
            self.report(error)
            return
        self.views[channel].axis = axis
        self.views[channel].update()

    def analyse(self):
        if not self.path or not (selected := self.selected()):
            return
        if len(selected) > TRACE_LIMIT:
            self.report(ValueError(f'Analyse up to {TRACE_LIMIT} channels at a time'))
            return
        try:
            self.analyse_selection(None, self.window(), selected)
        except (ValueError, ZeroDivisionError) as error:
            self.report(error)

    def analyse_selection(self, channel, window, selected=None):
        path = self.path
        if selected is None:
            selected = self.linked_channels(channel)

        def display(results):
            lines = [f'{path.name}  ·  {format_number(window.lower)}–{format_number(window.upper)} s']
            for item, result in results.items():
                lines += ['', channel_label(item), f"Samples  {result['count']:,}", f"Invalid  {result['missing']:,}"]
                for field in ('minimum', 'maximum', 'average', 'rms', 'stddev', 'span'):
                    if (value := result[field]) is not None:
                        lines.append(f'{field.title()}  {format_number(value)}')
            self.statistics.setPlainText('\n'.join(lines))

        self.query(lambda: analyse_range(path, selected, window), display)

    def cursor(self, channel, stamp):
        path = self.path
        window = self.views[channel].window
        selected = self.linked_channels(channel)

        def display(results):
            lines = [f'Cursor  {format_number(stamp)} s']
            for item, point in results.items():
                if point is None:
                    lines.append(f'{channel_label(item)}  ·  No observed sample')
                else:
                    value = 'Invalid source sample' if point.value is None else format_number(point.value)
                    lines.append(f'{channel_label(item)}  ·  {value} @ {format_number(point.stamp)} s  ·  record {point.record}'
                                 + (f' · quality 0x{point.quality:02x}' if point.quality is not None else ''))
                self.views[item].cursor = stamp
                self.views[item].update()
            self.cursor_values.setPlainText('\n'.join(lines))

        self.query(lambda: inspect_cursor(path, selected, window, stamp), display)
