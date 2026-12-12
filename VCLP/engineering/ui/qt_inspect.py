"""Offline SysInspect workspace for verified-reader MDF channel queries."""

from pathlib import Path

from PySide6.QtWidgets import QComboBox, QFileDialog, QLabel, QLineEdit

from engineering.sysinspect.offline import channels, display_series
from engineering.ui.qt_desktop import button, panel
from engineering.ui.qt_shell import Shell, Trace, heading


class SysInspect(Shell):
    def __init__(self, *, layout=None):
        super().__init__("SysInspect", layout=layout)
        self.path = None
        self.channels = []
        self.description = QLabel("Open an MDF recording")
        self.selector = QComboBox()
        self.start = QLineEdit("0")
        self.end = QLineEdit("60")
        self.trace = Trace()
        self.setCentralWidget(panel(heading("SysInspect"), self.description, self.trace))
        browser = self.dock("Session browser", panel(button("Open MDF…", self.choose), QLabel("Channel"),
                                           self.selector, QLabel("Start / end (s)"), self.start, self.end,
                                           button("Display range", self.plot)))
        browser.setMinimumWidth(225)
        self.restore_workspace()

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open verified MDF recording", filter="MDF4 (*.mf4)")
        if path:
            self.open_recording(path)

    def open_recording(self, path):
        path = Path(path)
        def loaded(rows):
            self.path, self.channels = path, rows
            self.selector.clear()
            for item in rows:
                self.selector.addItem(f"{item.name}  ·  group {item.group}:{item.index}")
            derived = next((index for index, item in enumerate(rows) if item.name == "Derived"), 0)
            self.selector.setCurrentIndex(derived if rows else -1)
            self.description.setText(f"{path.name} · {len(rows)} channels")
            self.trace.series([], "")
        self.submit(lambda: channels(path), loaded)

    def plot(self):
        index = self.selector.currentIndex()
        if not self.path or index < 0:
            return
        try:
            start, end = float(self.start.text()), float(self.end.text())
        except ValueError as error:
            self.report(error)
            return
        path, channel = self.path, self.channels[index]
        self.submit(lambda: display_series(path, channel, start, end),
                    lambda result: self.trace.series(result[1], result[0]))
