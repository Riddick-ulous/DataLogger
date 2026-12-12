"""Shared Qt Widgets shell for the experimental Engineering applications."""
from math import isfinite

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
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(190)
        self.points = ()
        self.unit = ""

    def series(self, points, unit):
        self.points, self.unit = tuple(points), unit
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor("#121f30"))
        bounds = QRectF(self.rect()).adjusted(66, 22, -20, -35)
        if bounds.width() < 5 or bounds.height() < 5:
            return
        points = [(x, y) for x, y in self.points if isfinite(x) and isfinite(y)]
        painter.setPen(QColor("#aebfd6"))
        if not points:
            painter.drawText(bounds, Qt.AlignCenter, "No samples in this display")
            return
        left, right = min(x for x, _ in points), max(x for x, _ in points)
        minimum, maximum = min(y for _, y in points), max(y for _, y in points)
        if minimum == maximum:
            minimum, maximum = minimum - .5, maximum + .5
        for line in range(5):
            y = bounds.top() + bounds.height() * line / 4
            painter.setPen(QColor("#7286a1"))
            value = maximum - (maximum - minimum) * line / 4
            painter.drawText(QRectF(3, y - 10, 57, 20), Qt.AlignRight | Qt.AlignVCenter, f"{value:.4g}")
            painter.setPen(QPen(QColor("#293d56")))
            painter.drawLine(QPointF(bounds.left(), y), QPointF(bounds.right(), y))
        painter.setPen(QPen(QColor("#67e5c4"), 2))
        def plot_point(x, y):
            return QPointF(bounds.left() + (x - left) / (right - left or 1) * bounds.width(),
                           bounds.bottom() - (y - minimum) / (maximum - minimum) * bounds.height())
        segment = []
        for x, y in self.points:
            if isfinite(x) and isfinite(y):
                segment.append(plot_point(x, y))
            elif segment:
                painter.drawPolyline(QPolygonF(segment))
                segment.clear()
        if segment:
            painter.drawPolyline(QPolygonF(segment))
            painter.drawEllipse(segment[-1], 3, 3)
        painter.setPen(QColor("#aebfd6"))
        painter.drawText(QRectF(bounds.left(), bounds.bottom() + 10, bounds.width(), 18),
                         Qt.AlignCenter, f"{left:.3f}–{right:.3f} s  ·  {self.unit or 'unitless'}")
