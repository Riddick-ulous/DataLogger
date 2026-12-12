"""Offline SysInspect workspace for verified-reader MDF channel queries."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QFileDialog, QLabel, QLineEdit,
                               QListWidget, QPlainTextEdit, QScrollArea)

from engineering.sysinspect.offline import analyse_range, channels, display_series, inspect_cursor
from engineering.ui.chart_format import Axis
from engineering.ui.qt_desktop import button, panel
from engineering.ui.qt_shell import Shell, Trace, heading
from engineering.ui.time_window import TimeWindow, format_number


TRACE_LIMIT = 16


def channel_label(channel):
    return f'{channel.name}  ·  {channel.group}:{channel.index}'


class SysInspect(Shell):
    def __init__(self, *, layout=None):
        super().__init__('SysInspect', layout=layout)
        self.path = None
        self.open_generation = 0
        self.busy = False
        self.channels = []
        self.views = {}
        self.description = QLabel('Open an MDF recording')
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        self.selector = QListWidget()
        self.selector.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.start = QLineEdit('0')
        self.end = QLineEdit('60')
        self.linked = QCheckBox('Link trace time windows')
        self.linked.setChecked(True)
        self.linked.toggled.connect(self.synchronize)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.setCentralWidget(panel(heading('SysInspect'), self.description, self.scroll))
        browser = self.dock('Session browser', panel(button('Open MDF…', self.choose), QLabel('Channels'),
                            self.selector, QLabel('Start / end (s)'), self.start, self.end, self.linked,
                            button('Display selection', self.plot)), Qt.DockWidgetArea.LeftDockWidgetArea)
        browser.setMinimumWidth(230)
        self.statistics = QPlainTextEdit()
        self.statistics.setReadOnly(True)
        self.cursor_values = QPlainTextEdit()
        self.cursor_values.setReadOnly(True)
        self.dock('Analysis', panel(button('Analyse full resolution', self.analyse), QLabel('Range statistics'),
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

    def choose(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Open MDF recording', filter='MDF4 (*.mf4)')
        if path:
            self.open_recording(path)

    def open_recording(self, path):
        path = Path(path)
        self.open_generation += 1
        generation = self.open_generation
        self.path = None
        self.selector.clear()
        self.axis_target.clear()
        self.views = {}
        self.scroll.setWidget(panel(QLabel('Loading recording…')))
        self.statistics.clear()
        self.cursor_values.clear()

        def loaded(rows):
            if generation != self.open_generation:
                return
            self.path, self.channels = path, rows
            self.selector.addItems([channel_label(item) for item in rows])
            derived = next((index for index, item in enumerate(rows) if item.name == 'Derived'), 0)
            if rows:
                self.selector.setCurrentRow(derived)
            self.description.setText(f'{path.name} · {len(rows)} channels')
            self.scroll.setWidget(panel(QLabel('Select channels and display a time range')))

        def failed(error):
            if generation == self.open_generation:
                self.scroll.setWidget(panel(QLabel('Recording unavailable')))
                self.report(error)

        self.submit(lambda: channels(path), loaded, failed)

    def selected(self):
        return [self.channels[index.row()] for index in self.selector.selectedIndexes()]

    def window(self):
        return TimeWindow.parse(self.start.text(), self.end.text())

    def query(self, work, show):
        if self.busy:
            self.statusBar().showMessage('MDF query in progress')
            return
        self.busy = True
        generation = self.open_generation

        def done(result):
            self.busy = False
            if generation == self.open_generation:
                show(result)

        def failed(error):
            self.busy = False
            if generation == self.open_generation:
                self.report(error)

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

        def work():
            return {channel: display_series(path, channel, window.lower, window.upper) for channel in selected}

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
                self.views[channel].series(points, unit, window)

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

    def change_window(self, channel, window):
        selected = tuple(self.views) if self.linked.isChecked() else (channel,)
        self.render(selected, window)

    def synchronize(self, linked):
        if linked and self.views:
            reference = next(iter(self.views.values())).window
            if any(view.window != reference for view in self.views.values()):
                self.render(tuple(self.views), reference)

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
            selected = tuple(self.views) if self.linked.isChecked() else (channel,)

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
        selected = tuple(self.views) if self.linked.isChecked() else (channel,)

        def display(results):
            lines = [f'Cursor  {format_number(stamp)} s']
            for item, point in results.items():
                if point is None:
                    lines.append(f'{channel_label(item)}  ·  No observed sample')
                else:
                    value = 'Invalid source sample' if point.value is None else format_number(point.value)
                    lines.append(f'{channel_label(item)}  ·  {value} @ {format_number(point.stamp)} s  ·  record {point.record}')
                self.views[item].cursor = stamp
                self.views[item].update()
            self.cursor_values.setPlainText('\n'.join(lines))

        self.query(lambda: inspect_cursor(path, selected, window, stamp), display)
