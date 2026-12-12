"""Independent display lifetimes adapted from ClusterManager widget_runtime.py.

Source revision f3cbf1a75549f68ec392381976df2f613d8dfae4. VCLP's remote
Engineering client owns subscriptions and the Acquisition Manager admits them.
"""

from collections import deque
from dataclasses import replace
from fractions import Fraction
import json
from time import monotonic_ns
from uuid import uuid4

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit, QProgressBar, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from engineering.ui.catalog_browser import MIME
from engineering.ui.qt_shell import Trace
from engineering.ui.time_window import finite, format_number
from engineering.ui.workspace import DisplayConfig


class LiveDisplay(QWidget):
    quality = Signal(str, str)
    bindRequested = Signal(object)
    removeRequested = Signal()

    def __init__(self, shell, config):
        super().__init__()
        self.shell, self.config = shell, config
        self.service = shell.service
        self.token = None
        self.active = self.polling = False
        self.dock = None
        self.setAcceptDrops(True)
        self.layout = QVBoxLayout(self)
        self.status = QLabel('Subscription stopped')
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.layout.addWidget(self.status)
        self.binding = QLabel()
        self.binding.setTextFormat(Qt.TextFormat.PlainText)
        self.binding.setWordWrap(True)
        self.layout.addWidget(self.binding)
        self.data = self.make_body(config.kind)
        self.layout.addWidget(self.data)
        self.provenance = QLabel()
        self.provenance.setTextFormat(Qt.TextFormat.PlainText)
        self.provenance.setWordWrap(True)
        self.layout.addWidget(self.provenance)
        self.title = QLineEdit(config.title)
        self.rate = QLineEdit(str(config.interval_ms))
        self.minimum = QLineEdit(str(config.gauge_min))
        self.maximum = QLineEdit(str(config.gauge_max))
        self.properties = QWidget()
        form = QFormLayout(self.properties)
        form.addRow('Title', self.title)
        form.addRow('Delivery interval (ms)', self.rate)
        if config.kind == 'Gauge':
            form.addRow('Gauge minimum', self.minimum)
            form.addRow('Gauge maximum', self.maximum)
        apply = QPushButton('Apply properties')
        apply.clicked.connect(self.apply_properties)
        form.addRow(apply)
        self.properties.hide()
        self.layout.addWidget(self.properties)
        actions = QHBoxLayout()
        for title, slot in (('Start', self.start), ('Stop', self.stop),
                            ('Properties', self.toggle_properties), ('Remove display', self.removeRequested.emit)):
            action = QPushButton(title)
            action.clicked.connect(slot)
            actions.addWidget(action)
        self.layout.addLayout(actions)
        self.last = {}
        self.points = deque(maxlen=512)
        self.origin = None
        self.update_bindings()

    def make_body(self, kind):
        if kind == 'Graph':
            return Trace()
        if kind == 'Gauge':
            body = QProgressBar()
            body.setRange(0, 1000)
            body.setTextVisible(False)
            return body
        if kind == 'Table':
            body = QTableWidget(0, 4)
            body.setHorizontalHeaderLabels(['Signal', 'Value', 'Quality', 'Source time (ns)'])
            body.horizontalHeader().setStretchLastSection(True)
            return body
        body = QLabel('Unavailable')
        body.setProperty('heading', kind == 'Numeric')
        body.setTextFormat(Qt.TextFormat.PlainText)
        body.setWordWrap(True)
        return body

    def toggle_properties(self):
        self.properties.setVisible(self.properties.isHidden())

    def apply_properties(self):
        try:
            self.reconfigure(replace(self.config, title=self.title.text(), interval_ms=int(self.rate.text()),
                                     gauge_min=int(self.minimum.text()), gauge_max=int(self.maximum.text())))
        except ValueError as error:
            self.shell.report(error)

    def update_bindings(self):
        labels = []
        for identity in self.config.bindings:
            row = self.shell.model.by_id(identity)
            labels.append(f"{row['name']}  ·  {row['unit']}" if row else f'{identity}  ·  unavailable')
        self.binding.setText('\n'.join(labels))

    def reconfigure(self, config: DisplayConfig):
        self.stop()
        self.config = config
        self.dock.setWindowTitle(config.title)
        self.update_bindings()

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME):
            event.acceptProposedAction()

    def dropEvent(self, event):
        raw = bytes(event.mimeData().data(MIME))
        if len(raw) > 1024:
            return
        try:
            identities = json.loads(raw)
            if not isinstance(identities, list):
                raise ValueError('Expected Catalog signal selection')
            self.bindRequested.emit(tuple(identities))
            event.acceptProposedAction()
        except ValueError as error:
            self.shell.report(error)

    def start(self):
        if self.token or not self.dock.isVisible():
            return
        device, key, config = self.shell.device, self.shell.credential, self.config
        if device is None:
            self.status.setText('Connect to a Virtual ECU first')
            return
        try:
            self.shell.validate_display_bindings(config)
        except ValueError as error:
            self.status.setText(str(error))
            return
        token = uuid4()
        self.token = token
        self.status.setText('Waiting for admission…')

        def admitted(_):
            if token == self.token:
                self.active = True
                self.status.setText('Admitted · waiting for observations')

        self.shell.submit(lambda: self.service.start_live(token, device, key, config.bindings, config.interval_ms),
                          admitted, lambda error: self.failed(token, error))

    def failed(self, token, error):
        if token == self.token:
            self.stop()
            self.status.setText(f'{getattr(error, "code", "UNAVAILABLE")} · {error}')

    def stop(self):
        token, self.token = self.token, None
        self.active = self.polling = False
        if token:
            self.shell.submit(lambda: self.service.close_live(token))
        self.last.clear()
        self.points.clear()
        self.origin = None
        self.status.setText('Subscription stopped')
        self.provenance.clear()
        for identity in self.config.bindings:
            self.quality.emit(identity, 'Unavailable')
        self.show_body(monotonic_ns())

    def poll(self):
        if not self.active or self.polling:
            return
        token = self.token
        self.polling = True

        def received(result):
            if token != self.token:
                return
            self.polling = False
            now = monotonic_ns()
            dropped_all = 0
            for identity, (rows, dropped) in result.items():
                dropped_all += dropped
                for index, (value, row) in enumerate(rows):
                    if not finite(value) or not row['quality'] & 1:
                        value = None
                    self.last[identity] = value, row, now
                    if isinstance(self.data, Trace):
                        source_ns = row['source_ns']
                        if self.origin is None:
                            self.origin = source_ns
                        stamp = Fraction(source_ns - self.origin, 10**9)
                        if index == 0 and dropped:
                            self.points.append((stamp, float('nan')))
                        self.points.append((stamp, float('nan') if value is None else value))
            if dropped_all:
                self.status.setText(f'Admitted · lost {dropped_all} queued observations')
            elif self.last:
                self.status.setText('Admitted')
            self.show_body(now)

        self.shell.submit(lambda: self.service.poll_live(token), received, lambda error: self.failed(token, error))

    def observation(self, identity, now):
        value, row, received = self.last.get(identity, (None, {}, now))
        if not row:
            return None, row, 'Unavailable'
        elapsed_ms = (now - received) // 1_000_000
        if elapsed_ms > max(1000, self.config.interval_ms * 3):
            return None, row, f'Stale · {elapsed_ms} ms since receipt'
        label = 'Valid' if value is not None else 'Invalid'
        return value, row, f"{label} · 0x{row['quality']:02x} · {elapsed_ms} ms since receipt"

    def show_body(self, now):
        results = []
        for identity in self.config.bindings:
            row = self.shell.model.by_id(identity)
            name, unit = (row['name'], row['unit']) if row else (identity, '')
            value, metadata, quality = self.observation(identity, now)
            rendered = 'Unavailable' if value is None else f'{format_number(value)} {unit if unit != "1" else ""}'.strip()
            results.append((name, unit, value, rendered, metadata, quality))
            if self.active:
                self.quality.emit(identity, quality.split(' · ', 1)[0])
        name, unit, value, rendered, metadata, quality = results[0]
        if isinstance(self.data, Trace):
            self.data.series(self.points, unit)
        elif isinstance(self.data, QProgressBar):
            if value is None:
                self.data.reset()
            else:
                low, high = self.config.gauge_min, self.config.gauge_max
                proportion = (Fraction(value) - low) / (high - low)
                self.data.setValue(int(max(0, min(1, proportion)) * 1000))
        elif isinstance(self.data, QTableWidget):
            self.data.setRowCount(len(results))
            for i, (name, _, _, rendered, metadata, quality) in enumerate(results):
                for j, text in enumerate((name, rendered, quality, str(metadata.get('source_ns', '—')))):
                    self.data.setItem(i, j, QTableWidgetItem(text))
        else:
            self.data.setText(quality if self.config.kind == 'Status' else rendered)
        if self.config.kind != 'Table':
            text = f'{rendered}  ·  {quality}'
            if metadata:
                text += (f"\nNode {metadata['node']} / core {metadata['core']} / task {metadata['task']}"
                         f" · boot {metadata['boot']} · generation {metadata['generation']}"
                         f"\nSource {metadata['source_ns']} ns · sequence {metadata['source_seq']}"
                         f" · commit {metadata['commit']} · dispatch {metadata['dispatch_ns']} ns")
            self.provenance.setText(text)


class DisplayRegistry:
    def __init__(self, factory):
        self.factory = factory
        self.views = {}

    def create(self, config):
        if config.id in self.views:
            raise ValueError('Duplicate display instance')
        view = self.factory(config)
        self.views[config.id] = view
        return view

    def remove(self, identity):
        view = self.views.pop(identity)
        view.stop()
        return view
