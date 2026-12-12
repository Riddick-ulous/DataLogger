"""Offline SysInspect workspace for verified-reader MDF channel queries."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFileDialog, QLabel, QLineEdit

from engineering.sysinspect.offline import channels, display_series, range_samples
from engineering.ui.cluster_chart_preview import ChartPreview
from engineering.ui.qt_desktop import button, panel
from engineering.ui.qt_shell import Shell, Trace, heading


class SysInspect(Shell):
    def __init__(self, *, layout=None, chart_source=None):
        super().__init__("SysInspect", layout=layout)
        self.path = None
        self.chart_source = chart_source
        self.analyser = None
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
        if chart_source is not None:
            self.statistics = QLabel("Select a channel and a time range")
            self.statistics.setTextFormat(Qt.TextFormat.PlainText)
            self.statistics.setWordWrap(True)
            self.dock("Range statistics", panel(button("Analyse full resolution", self.analyse), self.statistics))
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

    def selection(self):
        index = self.selector.currentIndex()
        if not self.path or index < 0:
            return
        try:
            start, end = float(self.start.text()), float(self.end.text())
        except ValueError as error:
            self.report(error)
            return
        return self.path, self.channels[index], start, end

    def plot(self):
        if request := self.selection():
            self.submit(lambda: display_series(*request),
                        lambda result: self.trace.series(result[1], result[0]))

    def analyse(self):
        request = self.selection()
        if not request:
            return
        path, channel, start, end = request

        def work():
            if self.analyser is None:
                self.analyser = ChartPreview(self.chart_source)
            return self.analyser.analyse(channel.name, range_samples(*request), start, end)

        def display(result):
            count, missing = result["count"], result["missing"]
            values = [f"{path.name} · {channel.name}", f"{start:g}–{end:g} s",
                      f"Samples  {count:,}", f"Invalid  {missing:,}"]
            for field in ("minimum", "maximum", "average", "rms", "stddev", "span"):
                value = result[field]
                if value is not None:
                    values.append(f"{field.title()}  {value:.6g}")
            self.statistics.setText("\n".join(values))

        self.submit(work, display)
