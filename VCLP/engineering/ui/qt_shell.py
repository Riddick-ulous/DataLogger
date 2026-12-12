"""Shared Qt Widgets shell for the experimental Engineering applications."""
from fractions import Fraction

from engineering.ui.chart_format import Axis
from engineering.ui.time_window import TimeWindow, finite, format_number

from PySide6.QtCore import QObject, QPointF, QRectF, QRunnable, QSettings, Qt, QThreadPool, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QDockWidget, QLabel, QMainWindow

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


class _Result(QObject):
    done = Signal(object, object)


class _Work(QRunnable):
    def __init__(self, work, result):
        super().__init__()
        self.work, self.result = work, result

    def run(self):
        try:
            self.result.done.emit(self.work(), None)
        except Exception as error:
            self.result.done.emit(None, error)


class Shell(QMainWindow):
    def __init__(self, app, *, layout=None):
        super().__init__()
        self.setWindowTitle(f"VCLP · {app}")
        self.setStyleSheet(STYLE)
        self.resize(1100, 740)
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(1)
        self.settings = QSettings("VCLP", app) if layout is None else QSettings(str(layout), QSettings.IniFormat)
        self.pending = set()
        self.closing = False
        self.closed = False

    def dock(self, name, widget, area=Qt.RightDockWidgetArea):
        dock = QDockWidget(name, self)
        dock.setObjectName(name)
        dock.setWidget(widget)
        self.addDockWidget(area, dock)
        if not hasattr(self, "displays"):
            self.displays = self.menuBar().addMenu("Displays")
        self.displays.addAction(dock.toggleViewAction())
        return dock

    def restore_workspace(self):
        if geometry := self.settings.value("geometry"):
            self.restoreGeometry(geometry)
        if docks := self.settings.value("docks"):
            self.restoreState(docks, 1)

    def report(self, error):
        code = getattr(error, "code", "UNAVAILABLE" if isinstance(error, OSError) else "REQUEST_FAILED")
        self.statusBar().showMessage(f"{code} · {error}")

    def submit(self, work, success=lambda _: None, failure=None):
        result = _Result(self)
        self.pending.add(result)

        def finished(value, error):
            self.pending.discard(result)
            result.deleteLater()
            if error is not None:
                (failure or self.report)(error)
            else:
                success(value)

        result.done.connect(finished, Qt.ConnectionType.QueuedConnection)
        self.pool.start(_Work(work, result))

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

        def finish(_):
            self.closed = True
            self.close()

        self.submit(self.cleanup, finish, finish)


def heading(text):
    label = QLabel(text)
    label.setProperty("heading", True)
    return label


class Trace(QLabel):
    """One trace and Y axis. Synchronize multiple views through windowChanged."""

    windowChanged = Signal(object)
    cursorRequested = Signal(object)
    rangeSelected = Signal(object)

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(155)
        self.points = ()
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

        def x_pixel(x):
            return bounds.left() + float((Fraction(x) - Fraction(left)) /
                                         (Fraction(right) - Fraction(left) or 1)) * bounds.width()

        def y_pixel(y):
            return bounds.bottom() - float((Fraction(y) - minimum) / (maximum - minimum)) * bounds.height()

        for line in range(5):
            y = bounds.top() + bounds.height() * line / 4
            painter.setPen(QColor("#7286a1"))
            value = maximum - (maximum - minimum) * Fraction(line, 4)
            painter.drawText(QRectF(3, y - 10, 90, 20), Qt.AlignRight | Qt.AlignVCenter, format_number(value)[:19])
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
                         f"{format_number(left)}–{format_number(right)} s  ·  {self.unit or 'unitless'}")

    @staticmethod
    def draw_segment(painter, segment):
        if len(segment) > 1:
            painter.drawPolyline(QPolygonF(segment))
        else:
            painter.drawEllipse(segment[0], 2, 2)
