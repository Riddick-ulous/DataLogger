"""Qt calibration workspace over the existing Engineering connection and CAL owner."""

import json

from PySide6.QtCore import Qt, QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QTabWidget,
                               QVBoxLayout, QWidget)

from engineering.ui.qt_shell import Trace
from engineering.ui.workspace import CalibrationView
from services.calibration.patch import MAX_EDITS


def action_row(layout, actions):
    row = QHBoxLayout()
    for title, callback in actions:
        button = QPushButton(title)
        button.clicked.connect(callback)
        row.addWidget(button)
    layout.addLayout(row)
    return row


class Workbench(QWidget):
    def __init__(self, admin):
        super().__init__()
        self.admin = admin
        self.snapshot = None
        self.drafts = {}
        self.comparison = None
        self.undo = []
        self.redo = []
        self.busy = False
        self.uncertain = False
        self.ticket = 0
        self.restore_plane = None
        layout = QVBoxLayout(self)
        self.search = QLineEdit()
        self.search.setMaxLength(160)
        self.search.setPlaceholderText('Find parameters by name, unit or UUID')
        self.search.textChanged.connect(self.filter)
        self.parameters = QListWidget()
        self.parameters.setMaximumHeight(105)
        self.parameters.currentRowChanged.connect(self.load_object)
        layout.addWidget(self.search)
        layout.addWidget(self.parameters)
        self.revision = QLabel('Connect to load Working Calibration')
        self.revision.setWordWrap(True)
        self.metadata = QLabel()
        self.metadata.setWordWrap(True)
        self.state = QLabel()
        self.state.setWordWrap(True)
        for label in (self.revision, self.metadata, self.state):
            label.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(label)
        tabs = self.tabs = QTabWidget()
        layout.addWidget(tabs)
        editor = QWidget()
        edits = QVBoxLayout(editor)
        self.plane = QComboBox()
        self.plane.currentTextChanged.connect(self.render)
        self.table = QTableWidget()
        self.table.itemChanged.connect(self.changed)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.curve = Trace(x_unit="")
        self.active_cell = QCheckBox('Highlight native Active Cell')
        self.active_cell.setChecked(True)
        self.active_cell.toggled.connect(self.render)
        edits.addWidget(self.plane)
        edits.addWidget(self.active_cell)
        edits.addWidget(self.table)
        edits.addWidget(self.curve)
        self.operand = QLineEdit()
        self.operand.setPlaceholderText('Signed increment, applied to selected cells')
        edits.addWidget(self.operand)
        action_row(edits, [('Paste TSV', self.paste), ('Queue increment', self.increment),
                           ('Discard drafts', self.discard), ('Commit patch', self.commit)])
        tabs.addTab(editor, 'Editor')
        datasets = QWidget()
        controls = QVBoxLayout(datasets)
        self.target = QLineEdit()
        self.target.setPlaceholderText('Dataset name or revision')
        self.ancestor = QLineEdit()
        self.ancestor.setPlaceholderText('Common ancestor name or revision')
        controls.addWidget(self.target)
        controls.addWidget(self.ancestor)
        action_row(controls, [('History', self.history), ('Freeze as name', self.freeze),
                              ('Compare', self.compare), ('Restore', self.restore)])
        action_row(controls, [('Preview three-way merge', self.preview_merge),
                              ('Commit merge', self.merge), ('Undo', self.undo_edit), ('Redo', self.redo_edit)])
        self.dataset_log = QPlainTextEdit(readOnly=True)
        controls.addWidget(self.dataset_log)
        tabs.addTab(datasets, 'Datasets')
        diagnostics = QWidget()
        diagnosis = QVBoxLayout(diagnostics)
        self.lookups = QPlainTextEdit(readOnly=True)
        action_row(diagnosis, [('Refresh native evidence', self.load_object)])
        diagnosis.addWidget(self.lookups)
        tabs.addTab(diagnostics, 'Active Cell')
        action_row(layout, [('Reload confirmed values', self.load_object)])

    def reset(self):
        self.ticket += 1
        self.snapshot = self.comparison = self.restore_plane = None
        self.drafts.clear()
        self.undo.clear()
        self.redo.clear()
        self.busy = self.uncertain = False
        self.state.clear()
        self.revision.setText('Working Calibration unavailable')
        self.metadata.clear()
        self.lookups.clear()
        self.dataset_log.clear()
        self.filter()
        self.render()

    def filter(self):
        active = self.key()
        query = self.search.text().casefold()
        rows = [node.descriptor for node in self.admin.model.nodes.values()
                if node.descriptor['kind'] in {'parameter', 'curve', 'map'}]
        with QSignalBlocker(self.parameters):
            self.parameters.clear()
            for row in sorted(rows, key=lambda row: row['name']):
                text = f"{row['name']}  ·  {row['unit']}  ·  {row['object_id']}"
                if query in text.casefold():
                    self.parameters.addItem(text)
                    item = self.parameters.item(self.parameters.count() - 1)
                    item.setData(Qt.ItemDataRole.UserRole, row['object_id'])
                    if row['object_id'] == active:
                        self.parameters.setCurrentItem(item)

    def key(self):
        selection = self.parameters.currentItem()
        return selection.data(Qt.ItemDataRole.UserRole) if selection else None

    def preferences(self, catalog_hash):
        return CalibrationView(catalog_hash, self.key(), self.search.text(),
                               self.plane.currentText(), self.active_cell.isChecked())

    def restore_preferences(self, prefs):
        self.reset()
        self.active_cell.setChecked(prefs.active_cell)
        self.search.setText(prefs.search)
        for index in range(self.parameters.count()):
            if self.parameters.item(index).data(Qt.ItemDataRole.UserRole) == prefs.object_id:
                self.restore_plane = prefs.plane
                with QSignalBlocker(self.parameters):
                    self.parameters.setCurrentRow(index)
                self.load_object()
                return
        self.parameters.setCurrentRow(-1)

    def load_object(self, *_):
        identity = self.key()
        if not identity or self.busy:
            return
        self.ticket += 1
        ticket = self.ticket

        def loaded(snapshot):
            if ticket == self.ticket and self.key() == identity:
                self.show_snapshot(snapshot)

        self.admin.request('calibration-view', loaded, object=identity)

    def show_snapshot(self, snapshot):
        previous = self.snapshot
        if previous is None or previous['revision'] != snapshot['revision'] or (
                previous['descriptor']['object_id'] != snapshot['descriptor']['object_id']):
            self.drafts.clear()
            self.comparison = None
        self.snapshot = snapshot
        row = snapshot['descriptor']
        self.revision.setText(f"Verified Working Calibration · {snapshot['revision']}" if not snapshot['fault']
                              else f"Uncertain Working Calibration · last confirmed {snapshot['revision']}")
        self.uncertain = snapshot['fault']
        limits = {key: row.get(key, row['type'].get(key)) for key in ('minimum', 'maximum', 'range')}
        fields = row['type'].get('fields', ())
        units = ', '.join(f"{field['name']}: {field.get('unit', '—')}" for field in fields if field['name'] in ('x', 'y'))
        self.metadata.setText(f"{row['name']} · {row['unit']}" + (f" · {units}" if units else '')
                              + ''.join(f' · {key} {value}' for key, value in limits.items() if value is not None))
        selected = self.restore_plane or self.plane.currentText()
        self.restore_plane = None
        with QSignalBlocker(self.plane):
            self.plane.clear()
            self.plane.addItems({'parameter': ['scalar'], 'curve': ['cell', 'x'], 'map': ['cell', 'x', 'y']}[row['kind']])
            if self.plane.findText(selected) >= 0:
                self.plane.setCurrentText(selected)
        observations = [trace | {'interpolation': ('application-reported' if trace['flags'] & 16 else 'standard'),
                                 'revision_status': ('current' if trace['revision'] == snapshot['revision']
                                                     else 'previous revision')}
                        for trace in snapshot['lookups']]
        self.lookups.setPlainText(json.dumps({'native_trace_drops': snapshot['trace_drops'],
                                             'observations': observations}, indent=2))
        self.render()

    def grid(self, value):
        plane = self.plane.currentText()
        if plane == 'scalar':
            return [[value]]
        if plane != 'cell':
            return [[item] for item in value[plane]]
        return value['values'] if 'y' in value else [[item] for item in value['values']]

    def render(self, *_):
        with QSignalBlocker(self.table):
            self.table.clear()
            if not self.snapshot or not self.plane.currentText():
                self.table.setRowCount(0)
                self.curve.hide()
                return
            value = self.snapshot['value']
            plane = self.plane.currentText()
            data = self.grid(value)
            self.table.setRowCount(len(data))
            self.table.setColumnCount(len(data[0]))
            if plane == 'cell':
                self.table.setVerticalHeaderLabels([str(item) for item in value['x']])
                if 'y' in value:
                    self.table.setHorizontalHeaderLabels([str(item) for item in value['y']])
            actual = {tuple(cell): trace for trace in self.snapshot['lookups']
                      if self.active_cell.isChecked() and trace['revision'] == self.snapshot['revision'] and not trace['status']
                      for cell in ((trace['cells'][0], trace['cells'][2]), (trace['cells'][1], trace['cells'][2]),
                                   (trace['cells'][0], trace['cells'][3]), (trace['cells'][1], trace['cells'][3]))}
            compared = self.grid(self.comparison) if self.comparison is not None else []
            for r, row in enumerate(data):
                for c, confirmed in enumerate(row):
                    draft = self.drafts.get(self.location(r, c))
                    item = QTableWidgetItem(json.dumps(draft['value'] if draft and draft['operation'] == 'set' else confirmed))
                    if draft:
                        item.setBackground(QColor('#70551c'))
                        item.setToolTip(f"Draft {draft['operation']} {draft['value']} · confirmed {confirmed}")
                    elif r < len(compared) and c < len(compared[r]) and compared[r][c] != confirmed:
                        item.setBackground(QColor('#64485f'))
                        item.setToolTip(f'Compared dataset value {compared[r][c]}')
                    elif plane == 'cell' and (r, c) in actual:
                        item.setBackground(QColor('#215b65'))
                        item.setToolTip(f"Native lookup weights {actual[r, c]['weights']}")
                    self.table.setItem(r, c, item)
            self.curve.setVisible(self.snapshot['descriptor']['kind'] == 'curve')
            if self.curve.isVisible():
                self.curve.series(zip(value['x'], value['values']), self.snapshot['descriptor']['unit'])

    def location(self, row, column):
        descriptor = self.snapshot['descriptor']
        plane = self.plane.currentText()
        indices = () if plane == 'scalar' else (row, column) if plane == 'cell' and descriptor['kind'] == 'map' else (row,)
        return descriptor['object_id'], plane, indices

    def queue(self, cells, operation):
        if self.busy or self.uncertain or self.snapshot is None or self.key() != self.snapshot['descriptor']['object_id']:
            raise ValueError('Load the confirmed Working Calibration before editing')
        pending = dict(self.drafts)
        for row, col, value in cells:
            obj, plane, indices = location = self.location(row, col)
            pending[location] = dict(object=obj, plane=plane, coordinates=list(indices), operation=operation, value=value)
        if not 1 <= len(pending) <= MAX_EDITS:
            raise ValueError(f'At most {MAX_EDITS} distinct cells per host patch')
        self.drafts = pending
        self.state.setText(f'{len(pending)} pending edits · commit for ECU validation')
        self.render()

    def changed(self, item):
        self.edit(lambda: self.queue([(item.row(), item.column(), json.loads(item.text()))], 'set'))

    def edit(self, operation):
        try:
            operation()
        except (ValueError, TypeError) as error:
            self.state.setText(f'REJECTED · {error}')
            self.render()

    def paste(self):
        def work():
            data = [row.split('\t') for row in QApplication.clipboard().text().splitlines()]
            r, c = self.table.currentRow(), self.table.currentColumn()
            if (r < 0 or not data or len(data) + r > self.table.rowCount()
                    or any(len(row) + c > self.table.columnCount() for row in data)
                    or sum(map(len, data)) > MAX_EDITS):
                raise ValueError('Paste must fit the table and host patch budget')
            self.queue([(r + i, c + j, json.loads(value)) for i, row in enumerate(data)
                        for j, value in enumerate(row)], 'set')
        self.edit(work)

    def increment(self):
        def work():
            if self.plane.currentText() != 'cell':
                raise ValueError('Increment is available for curve and map cells')
            cells = self.table.selectedIndexes()
            if not cells or len(cells) > MAX_EDITS:
                raise ValueError('Select cells within the host patch budget')
            self.queue([(i.row(), i.column(), json.loads(self.operand.text())) for i in cells], 'add')
        self.edit(work)

    def discard(self):
        if not self.busy:
            self.drafts.clear()
            self.state.setText('Drafts cleared')
            self.render()

    def fields(self):
        if self.snapshot is None or self.busy or self.uncertain:
            raise ValueError('Load a confirmed revision first')
        return {'base': self.snapshot['revision']}

    def history(self):
        self.admin.request('dataset-list', lambda result: self.dataset_log.setPlainText(json.dumps(result, indent=2)))

    def freeze(self):
        self.edit(lambda: self.admin.request('dataset-freeze', lambda revision: self.history(),
                                             **self.fields(), name=self.target.text().strip()))

    def show_difference(self, result):
        self.dataset_log.setPlainText(json.dumps(result, indent=2))
        changes = result.get('changes', {})
        self.comparison = changes.get(self.key(), (None, None))[1]
        self.render()

    def compare(self):
        self.edit(lambda: self.admin.request('dataset-compare', self.show_difference,
                                             **self.fields(), target=self.target.text().strip()))

    def preview_merge(self):
        self.edit(lambda: self.admin.request('dataset-merge', self.show_difference, **self.fields(),
                                             ancestor=self.ancestor.text().strip(), target=self.target.text().strip()))

    def commit(self):
        self.edit(lambda: self.transact('calibration-patch', edits=list(self.drafts.values())))

    def merge(self):
        self.edit(lambda: self.transact('dataset-merge', ancestor=self.ancestor.text().strip(),
                                        target=self.target.text().strip()))

    def restore(self):
        self.edit(lambda: self.transact('dataset-restore', target=self.target.text().strip()))

    def undo_edit(self):
        if self.undo:
            self.edit(lambda: self.transact('dataset-restore', target=self.undo[-1][0], direction='undo'))

    def redo_edit(self):
        if self.redo:
            self.edit(lambda: self.transact('dataset-restore', target=self.redo[-1][1], direction='redo'))

    def transact(self, command, direction=None, **fields):
        base = self.fields()['base']
        device, key = self.admin.device, self.admin.credential
        if not device:
            raise ValueError('Connect to a Virtual ECU first')
        if (direction == 'undo' and base != self.undo[-1][1]
                or direction == 'redo' and base != self.redo[-1][0]):
            raise ValueError('Working Calibration changed since the edit')
        self.busy = True
        self.state.setText('PENDING · waiting for verified ECU activation')

        def done(result):
            self.busy = False
            status = result['state']
            self.state.setText(f"{status} · {result.get('target', result.get('conflicts', result.get('detail', '')))}")
            self.dataset_log.setPlainText(json.dumps(result, indent=2))
            if status == 'CONFIRMED':
                if direction == 'undo':
                    self.redo.append(self.undo.pop())
                elif direction == 'redo':
                    self.undo.append(self.redo.pop())
                else:
                    self.undo.append((base, result['target']))
                    self.redo.clear()
                self.drafts.clear()
                self.load_object()
            elif status == 'UNCERTAIN':
                self.uncertain = True

        def failed(error):
            self.busy = False
            self.state.setText(f'REJECTED · {error}')

        self.admin.submit_connected(lambda: self.admin.service.commit_workbench(device, key, command, base=base, **fields),
                                    done, failed)
