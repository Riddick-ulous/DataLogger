"""Shared Qt Widgets shell for the experimental Engineering applications."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from engineering.ui.chart_format import Axis
from engineering.ui.time_window import TimeWindow, finite, format_number

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDockWidget, QFileDialog, QInputDialog, QLabel, QMainWindow

from engineering.ui.workspace import MAX_FILE, Workspace, load_workspace, save_workspace

STYLE = """
QMainWindow, QWidget { background: #101927; color: #e2e8f4; font-size: 13px; }
QDockWidget { font-weight: 600; }
QDockWidget::title { background: #1b2b40; padding: 8px; }
QLabel[heading="true"] { font-size: 28px; font-weight: 650; color: #f0f5ff; padding: 4px 0; }
QLineEdit, QComboBox, QPlainTextEdit, QTableView, QTableWidget {
    background: #152337; border: 1px solid #30445e; border-radius: 4px; padding: 5px;
    selection-background-color: #285d6e;
}
QHeaderView::section { background: #1b2b40; padding: 7px; color: #b7c8df; border: 0; }
QPushButton { background: #243850; padding: 7px 12px; border: 1px solid #3c5371; border-radius: 4px; }
QPushButton:hover { background: #34516e; }
QPushButton:disabled { color: #8290a3; }
QStatusBar { background: #17263a; color: #b7c8df; }
"""


class Shell(QMainWindow):
    def __init__(self, app, *, layout=None):
        super().__init__()
        self.app_name = app
        self.setWindowTitle(f"VCLP · {app}")
        self.setDockNestingEnabled(True)
        self.setStyleSheet(STYLE)
        self.resize(1100, 740)
        self._workers = []
        self.pool = self.worker_pool()
        self.settings = QSettings("VCLP", app) if layout is None else QSettings(str(layout), QSettings.IniFormat)
        self.pending = {}
        self._shutdown = None
        self._completions = QTimer(self, interval=10)
        self._completions.timeout.connect(self._deliver_completed)
        self.closing = False
        self.closed = False
        self.workspace_menu = self.menuBar().addMenu('Workspace')
        self.workspace_menu.addAction('Save named profile…', self.save_profile_dialog)
        self.workspace_menu.addAction('Load profile…', self.load_profile_dialog)
        self.workspace_menu.addAction('Import legacy dock layout…', self.import_layout_dialog)

    def dock(self, name, widget, area=Qt.RightDockWidgetArea, *, key=None):
        dock = QDockWidget(name, self)
        dock.setObjectName(key or name)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        if not hasattr(self, "displays"):
            self.displays = self.menuBar().addMenu("Displays")
        self.displays.addAction(dock.toggleViewAction())
        return dock

    def workspace_displays(self):
        return ()

    def install_workspace_displays(self, displays):
        if displays:
            raise ValueError('This application does not support live workspace displays')

    def workspace(self, name):
        return Workspace(name, self.app_name, bytes(self.saveGeometry()), bytes(self.saveState(1)),
                         self.workspace_displays())

    def apply_workspace(self, profile):
        if profile.application != self.app_name:
            raise ValueError('Profile belongs to a different application')
        previous = self.workspace('Previous layout')
        self.install_workspace_displays(profile.displays)
        if ((profile.geometry and not self.restoreGeometry(QByteArray(profile.geometry))) or
                (profile.docks and not self.restoreState(QByteArray(profile.docks), 1))):
            self.install_workspace_displays(previous.displays)
            self.restoreGeometry(QByteArray(previous.geometry))
            self.restoreState(QByteArray(previous.docks), 1)
            raise ValueError('Qt could not restore this profile layout')
        self.statusBar().showMessage(f'Workspace · {profile.name}')

    def save_profile_dialog(self):
        name, ok = QInputDialog.getText(self, 'Workspace name', 'Profile name')
        if not ok:
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Save workspace profile', '', 'Workspace (*.json)')
        if path:
            try:
                save_workspace(path, self.workspace(name))
            except (OSError, ValueError) as error:
                self.report(error)

    def load_profile(self, path):
        try:
            self.apply_workspace(load_workspace(path))
        except (OSError, ValueError) as error:
            self.report(error)

    def load_profile_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Load workspace profile', '', 'Workspace (*.json)')
        if path:
            self.load_profile(path)

    def import_layout_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Import legacy VCLP dock layout', '', 'Qt layout (*.ini)')
        if not path:
            return
        try:
            if Path(path).stat().st_size > MAX_FILE:
                raise ValueError('Legacy layout exceeds the size budget')
            settings = QSettings(path, QSettings.IniFormat)
            geometry, docks = (settings.value(field, QByteArray()) for field in ('geometry', 'docks'))
            if not isinstance(geometry, QByteArray) or not isinstance(docks, QByteArray) or not (geometry or docks):
                raise ValueError('The legacy file contains no supported Qt layout')
            self.apply_workspace(Workspace(Path(path).stem, self.app_name, bytes(geometry), bytes(docks),
                                           self.workspace_displays()))
        except (OSError, ValueError) as error:
            self.report(error)

    def restore_workspace(self):
        if geometry := self.settings.value("geometry"):
            self.restoreGeometry(geometry)
        if docks := self.settings.value("docks"):
            self.restoreState(docks, 1)

    def report(self, error):
        code = getattr(error, "code", "UNAVAILABLE" if isinstance(error, OSError) else "REQUEST_FAILED")
        self.statusBar().showMessage(f"{code} · {error}")

    def worker_pool(self):
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix=self.app_name)
        self._workers.append(pool)
        return pool

    def submit(self, work, success=lambda _: None, failure=None, *, pool=None):
        if self.closing:
            return
        future = (self.pool if pool is None else pool).submit(work)
        self.pending[future] = (success, failure)
        if not self._completions.isActive():
            self._completions.start()

    def _deliver_completed(self):
        # Worker threads never emit a Qt signal or own a Qt reply object.
        # Deliver and release callbacks only on the GUI thread.
        for future in tuple(self.pending):
            if not future.done():
                continue
            success, failure = self.pending.pop(future)
            if self.closing:
                continue
            try:
                value = future.result()
            except Exception as error:
                (failure or self.report)(error)
            else:
                success(value)
        if self.pending:
            return
        if not self.closing:
            self._completions.stop()
        elif self._shutdown is None:
            self._shutdown = self.pool.submit(self.cleanup)
        elif self._shutdown.done():
            self._completions.stop()
            try:
                self._shutdown.result()
            except Exception as error:
                self.report(error)
            for pool in self._workers:
                pool.shutdown()
            self.closed = True
            self.close()

    def cleanup(self):
        pass

    def closeEvent(self, event):
        if self.closed:
            event.accept()
            return
        event.ignore()
        if self.closing:
            return
        self.closing = True
        self.settings.setValue("docks", self.saveState(1))
        self.settings.setValue("geometry", self.saveGeometry())

        self._completions.start()


def heading(text):
    label = QLabel(text)
    label.setProperty("heading", True)
    return label


class Trace(QLabel):
    """One trace and Y axis. Synchronize multiple views through windowChanged."""

    windowChanged = Signal(object)
    cursorRequested = Signal(object)
    rangeSelected = Signal(object)

    def __init__(self, *, x_unit="s"):
        super().__init__()
        self.setMinimumHeight(155)
        self.points = ()
        self.x_unit = x_unit
        self.unit = ""
        self.window = None
        self.axis = Axis()
        self.cursor = None
        self.drag = None

    def series(self, points, unit, window=None):
        self.points, self.unit, self.window = tuple(points), unit, window
        self.cursor = None
        self.update()

    def plot_bounds(self):
        return QRectF(self.rect()).adjusted(99, 14, -20, -32)

    def _position(self, event):
        bounds = self.plot_bounds()
        fraction = (event.position().x() - bounds.left()) / max(1, bounds.width())
        return Fraction(max(0., min(1., fraction))).limit_denominator(1_000_000)

    def wheelEvent(self, event):
        if self.window is None or not event.angleDelta().y():
            super().wheelEvent(event)
            return
        scale = Fraction(4, 5) if event.angleDelta().y() > 0 else Fraction(5, 4)
        self.windowChanged.emit(self.window.zoom(self._position(event), scale))
        event.accept()

    def mousePressEvent(self, event):
        if self.window is not None and self.plot_bounds().contains(event.position()):
            self.drag = self._position(event)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if self.drag is None or self.window is None:
            super().mouseReleaseEvent(event)
            return
        start, end = self.drag, self._position(event)
        self.drag = None
        if event.button() == Qt.MouseButton.RightButton:
            self.windowChanged.emit(self.window.pan(start - end))
        elif event.button() == Qt.MouseButton.LeftButton:
            if abs(end - start) > Fraction(1, 100):
                self.rangeSelected.emit(TimeWindow(self.window.stamp(min(start, end)),
                                                   self.window.stamp(max(start, end))))
            else:
                self.cursor = self.window.stamp(end)
                self.cursorRequested.emit(self.cursor)
                self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#121f30"))
        bounds = self.plot_bounds()
        if bounds.width() < 5 or bounds.height() < 5:
            return
        points = [(x, y) for x, y in self.points if finite(x) and finite(y)]
        painter.setPen(QColor("#aebfd6"))
        if not points:
            painter.drawText(bounds, Qt.AlignCenter, "No valid samples in this range")
            return
        if self.window:
            left, right = self.window.lower, self.window.upper
        else:
            left, right = min(x for x, _ in points), max(x for x, _ in points)
        minimum, maximum = self.axis.bounds([y for _, y in points])

        def display_fraction(value):
            # The painter clips to the viewport. Keep outliers within its
            # coordinate range, including extreme finite Binary64 values.
            return float(max(-1000, min(1000, value)))

        x_origin, x_span = Fraction(left), Fraction(right) - Fraction(left) or 1

        def x_pixel(x):
            return bounds.left() + display_fraction((Fraction(x) - x_origin) / x_span) * bounds.width()

        def y_pixel(y):
            return bounds.bottom() - display_fraction((Fraction(y) - minimum) / (maximum - minimum)) * bounds.height()

        for line in range(5):
            y = bounds.top() + bounds.height() * line / 4
            painter.setPen(QColor("#7286a1"))
            value = maximum - (maximum - minimum) * Fraction(line, 4)
            label = format_number(value)
            if len(label) > 13:
                label = f'≈{Decimal(value.numerator) / Decimal(value.denominator):.5g}'
            painter.drawText(QRectF(3, y - 10, 90, 20), Qt.AlignRight | Qt.AlignVCenter, label)
            painter.setPen(QColor("#293d56"))
            painter.drawLine(QPointF(bounds.left(), y), QPointF(bounds.right(), y))
        painter.save()
        painter.setClipRect(bounds)
        if self.axis.reference is not None:
            y = y_pixel(self.axis.reference)
            painter.setPen(QColor("#dbad6c"))
            painter.drawLine(QPointF(bounds.left(), y), QPointF(bounds.right(), y))
        painter.setPen(QColor("#67e5c4"))
        segment = []
        for x, y in self.points:
            if finite(x) and finite(y):
                segment.append(QPointF(x_pixel(x), y_pixel(y)))
            elif segment:
                self.draw_segment(painter, segment)
                segment.clear()
        if segment:
            self.draw_segment(painter, segment)
        if self.cursor is not None:
            x = x_pixel(self.cursor)
            painter.setPen(QColor("#aebfd6"))
            painter.drawLine(QPointF(x, bounds.top()), QPointF(x, bounds.bottom()))
        painter.restore()
        painter.setPen(QColor("#aebfd6"))
        painter.drawText(QRectF(bounds.left(), bounds.bottom() + 6, bounds.width(), 18), Qt.AlignCenter,
                         f"{format_number(left)}–{format_number(right)} {self.x_unit}  ·  {self.unit or 'unitless'}")

    @staticmethod
    def draw_segment(painter, segment):
        if len(segment) > 1:
            painter.drawPolyline(QPolygonF(segment))
        else:
            painter.drawEllipse(segment[0], 2, 2)
