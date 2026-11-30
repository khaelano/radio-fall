"""Shared Qt jobs, signal bridge, and presentation tokens for sessions."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6 import QtCore, QtGui, QtWidgets

PHASE_COLORS = {
    "countdown": "#b98119",
    "action": "#16865d",
    "recovery": "#3375bc",
    "fault": "#c04f4f",
    "waiting": "#807465",
    "ready": "#6c7686",
    "review": "#7765ac",
    "complete": "#16865d",
    "closed": "#6c7686",
}
STATUS_COLORS = {
    "ok": "#16865d",
    "warning": "#b98119",
    "error": "#c04f4f",
    "off": "#6c7686",
}


def apply_theme(app: QtWidgets.QApplication, dark: bool = False) -> None:
    """Apply Fusion with a consistent light or dark palette and spacing."""
    app.setStyle("Fusion")
    palette = QtGui.QPalette()
    for role, color in (
        (QtGui.QPalette.Window, "#181e27" if dark else "#f1f3f6"),
        (QtGui.QPalette.Base, "#222a36" if dark else "#ffffff"),
        (QtGui.QPalette.AlternateBase, "#293341" if dark else "#f5f7fa"),
        (QtGui.QPalette.Text, "#edf1f6" if dark else "#1e2938"),
        (QtGui.QPalette.WindowText, "#edf1f6" if dark else "#1e2938"),
        (QtGui.QPalette.Button, "#293341" if dark else "#ffffff"),
        (QtGui.QPalette.ButtonText, "#edf1f6" if dark else "#1e2938"),
        (QtGui.QPalette.Highlight, "#3375bc"),
        (QtGui.QPalette.HighlightedText, "#ffffff"),
    ):
        palette.setColor(role, QtGui.QColor(color))
    app.setPalette(palette)
    app.setFont(QtGui.QFont("Sans Serif", 11))
    app.setStyleSheet("""
        QPushButton { padding: 8px 16px; border-radius: 5px; }
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox { padding: 6px; }
        QGroupBox { font-weight: 600; margin-top: 12px; padding: 12px; }
        QGroupBox::title { subcontrol-origin: margin; left: 12px; }
        QTableWidget, QTreeWidget, QListWidget { border: 0; }
        QProgressBar { min-height: 16px; text-align: center; }
    """)


def label(text: str = "", *, size: int = 11, bold: bool = False) -> QtWidgets.QLabel:
    """Create a wrapping label with a predictable type size."""
    widget = QtWidgets.QLabel(text)
    widget.setWordWrap(True)
    font = widget.font()
    font.setPointSize(size)
    font.setBold(bold)
    widget.setFont(font)
    widget.setTextFormat(QtCore.Qt.PlainText)
    return widget


def button(text: str, callback: Callable, layout: Any = None) -> QtWidgets.QPushButton:
    """Create a button and optionally append it to a layout."""
    widget = QtWidgets.QPushButton(text)
    widget.clicked.connect(callback)
    if layout is not None:
        layout.addWidget(widget)
    return widget


class Bridge(QtCore.QObject):
    """Cross-thread events delivered to the GUI through queued Qt signals."""

    snapshot = QtCore.Signal(object)


class JobSignals(QtCore.QObject):
    """Completion of one cancellable background job."""

    done = QtCore.Signal(object)
    failed = QtCore.Signal(str)
    progress = QtCore.Signal(str)
    finished = QtCore.Signal()


class Cancelled(Exception):
    """A background result is no longer needed."""


class Job(QtCore.QRunnable):
    """Run blocking work outside the GUI and suppress cancelled results.

    The operation receives a progress callback and a cancellation event. Long
    operations check the event between native calls; native calls in progress
    finish normally, with their results discarded when cancelled.
    """

    def __init__(self, operation: Callable) -> None:
        super().__init__()
        self.signals = JobSignals()
        self.cancelled = threading.Event()
        self.operation = operation

    def run(self) -> None:
        """Execute and report errors without escaping a Qt callback."""
        try:
            result = self.operation(self.signals.progress.emit, self.cancelled)
            if not self.cancelled.is_set():
                self.signals.done.emit(result)
        except Cancelled:
            pass
        except Exception as exc:  # noqa: BLE001 - worker boundary
            if not self.cancelled.is_set():
                self.signals.failed.emit(str(exc))
        finally:
            self.signals.finished.emit()


class Jobs(QtCore.QObject):
    """Keep workers alive until they finish; never block the GUI on a join."""

    def __init__(self, parent: QtCore.QObject) -> None:
        super().__init__(parent)
        self.active: list[Job] = []
        self.pool = QtCore.QThreadPool.globalInstance()

    def start(
        self,
        operation: Callable,
        done: Callable,
        failed: Callable,
        progress: Callable | None = None,
    ) -> Job:
        """Start one job and connect its callbacks on the GUI thread."""
        job = Job(operation)
        self.active.append(job)
        job.signals.done.connect(done, QtCore.Qt.QueuedConnection)
        job.signals.failed.connect(failed, QtCore.Qt.QueuedConnection)
        if progress is not None:
            job.signals.progress.connect(progress, QtCore.Qt.QueuedConnection)
        job.signals.finished.connect(
            lambda: self.active.remove(job), QtCore.Qt.QueuedConnection
        )
        self.pool.start(job)
        return job

    def cancel(self) -> None:
        """Cancel every outstanding result and request cooperative cancellation."""
        for job in self.active:
            job.cancelled.set()
