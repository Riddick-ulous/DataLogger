"""Bounded read-only CAN view on the experimental Engineering adapter."""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QCheckBox, QComboBox, QLabel, QLineEdit, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget


class CanMonitor(QWidget):
    def __init__(self, owner):
        super().__init__()
        self.owner = owner
        self.bus = QComboBox()
        self.bus.addItems(['All buses', '0', '1', '2', '3'])
        self.identifier = QLineEdit()
        self.identifier.setPlaceholderText('Identifier, e.g. 0x321')
        self.active = QCheckBox('Observe CAN')
        self.status = QLabel('Unavailable')
        self.table = QTableWidget(0, 10)
        self.table.setHorizontalHeaderLabels(['Bus', 'ID', 'Direction', 'DLC', 'Bytes', 'Flags',
                                              'Source ns', 'RX ns', 'Observed Hz', 'Payload'])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout = QVBoxLayout(self)
        for widget in (self.bus, self.identifier, self.active, self.status, self.table):
            layout.addWidget(widget)
        self.reset()
        self.timer = QTimer(self, interval=200)
        self.timer.timeout.connect(self.poll)
        self.timer.start()

    def reset(self):
        self.cursor = self.loss = 0
        self.pending = False
        self.previous = {}
        self.table.setRowCount(0)
        self.status.setText('Unavailable')

    def poll(self):
        owner = self.owner
        if not self.isVisible() or not self.active.isChecked() or self.pending or not owner.device:
            return
        if 'passive-can-observation' not in owner.device.capabilities:
            self.status.setText('CAN observation unavailable on this device')
            return
        try:
            identifier = int(self.identifier.text(), 0) if self.identifier.text().strip() else None
        except ValueError:
            self.status.setText('Enter a decimal or hexadecimal identifier')
            return
        bus = self.bus.currentIndex() - 1
        device, key, cursor = owner.device, owner.credential, self.cursor
        self.pending = True
        owner.submit_connected(lambda: owner.service.request(device, key, 'can-observe', after=cursor,
                               bus=None if bus < 0 else bus, identifier=identifier), self.show_frames, self.failed)

    def failed(self, error):
        self.pending = False
        self.status.setText(str(error))
        self.active.setChecked(False)

    def show_frames(self, result):
        self.pending = False
        self.cursor = result['cursor']
        lost = result['overwritten_before_filter']
        self.loss += lost
        if lost:
            self.previous.clear()
        counts = ', '.join(map(str, result['observed_bus_counts']))
        self.status.setText(f'Bus counts {counts} · overwritten {self.loss} · bus load unavailable')
        if not result['frames']:
            return
        self.table.setRowCount(len(result['frames']))
        for index, row in enumerate(result['frames']):
            signature = (row['bus'], row['identifier'], row['direction'], row['ide'])
            timestamp = row['rx_ns']
            prior = self.previous.get(signature)
            if len(self.previous) >= 256 and signature not in self.previous:
                self.previous.clear()
            self.previous[signature] = timestamp
            flags = ' '.join(name.upper() if row[name] else ('ESI unavailable' if row[name] is None else '')
                             for name in ('fd', 'brs', 'esi', 'ide')).strip()
            cells = (row['bus'], hex(row['identifier']), row['direction'], row['dlc'], row['length'], flags,
                     row['source_ns'], timestamp, f'{1e9 / (timestamp-prior):.2f}' if prior is not None
                     and timestamp > prior else 'Unavailable', row['payload'])
            for col, value in enumerate(cells):
                self.table.setItem(index, col, QTableWidgetItem(str(value)))
