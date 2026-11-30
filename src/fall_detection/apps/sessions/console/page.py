"""Operator console; every command and enabled state comes from the engine."""

from __future__ import annotations

import html
import math
import time

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from fall_detection.recording.engine import AddNote, RevisePlan, Snapshot
from fall_detection.recording.views import console_view, performer_view

from ..widgets import PHASE_COLORS, STATUS_COLORS, button, label
from .performer import PerformerWindow
from .queue_editor import QueueEditor


class ConsolePage(QtWidgets.QWidget):
    """Display snapshots, send commands, and keep all blocking work elsewhere."""

    close_requested = QtCore.Signal()
    disable_camera = QtCore.Signal()
    interrupt_requested = QtCore.Signal()

    def __init__(self) -> None:
        super().__init__()
        self.runner = None
        self.snapshot: Snapshot | None = None
        self.view = None
        self.queue_signature = None
        self.preview_ns = 0
        self.dashboard = None
        self.opened_at = self.last_motion_at = 0.0
        self.motion_curves = {}
        self.performer = PerformerWindow()
        layout = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        self.heading = label(size=18, bold=True)
        top.addWidget(self.heading, 1)
        self.elapsed = label()
        top.addWidget(self.elapsed)
        button("Performer screen", self.performer.present, top)
        button("Close session  Ctrl+W", self.close_requested.emit, top)
        layout.addLayout(top)
        self.health = label()
        self.health.setTextFormat(QtCore.Qt.RichText)
        layout.addWidget(self.health)
        self.banner = label()
        self.banner.setStyleSheet("color: #c04f4f")
        layout.addWidget(self.banner)
        split = QtWidgets.QSplitter()
        now = QtWidgets.QGroupBox("NOW")
        left = QtWidgets.QVBoxLayout(now)
        self.phase = label(size=14, bold=True)
        self.title = label(size=26, bold=True)
        self.meta = label()
        self.setup = label(bold=True)
        self.instruction = label(size=17)
        self.phase_timing = label()
        self.phase_bar = QtWidgets.QProgressBar()
        self.phase_bar.setRange(0, 1000)
        for widget in (
            self.phase,
            self.title,
            self.meta,
            self.setup,
            self.instruction,
            self.phase_timing,
            self.phase_bar,
        ):
            left.addWidget(widget)
        self.primary = button("Start trial  Space", self.primary_action, left)
        self.primary.setMinimumHeight(60)
        self.primary.setFont(QtGui.QFont("Sans Serif", 18, QtGui.QFont.Bold))
        secondary = QtWidgets.QHBoxLayout()
        self.secondary = [
            button(
                text, lambda _checked=False, i=i: self.secondary_action(i), secondary
            )
            for i, text in enumerate(("Retry  R", "Skip  S", "Abort  Esc"))
        ]
        left.addLayout(secondary)
        self.review = label()
        left.addWidget(self.review)
        left.addStretch()
        split.addWidget(now)
        queue_box = QtWidgets.QGroupBox("QUEUE · by setup")
        right = QtWidgets.QVBoxLayout(queue_box)
        self.queue = QtWidgets.QTreeWidget()
        self.queue.setHeaderLabels(["Trial", "Activity", "State"])
        self.queue.header().setSectionResizeMode(1, QtWidgets.QHeaderView.Stretch)
        right.addWidget(self.queue)
        self.edit_button = button("Edit queue  E", self.edit_queue, right)
        split.addWidget(queue_box)
        split.setSizes([720, 440])
        layout.addWidget(split, 3)
        bottom = QtWidgets.QHBoxLayout()
        self.camera = label("Camera off")
        self.camera.setMinimumSize(240, 135)
        self.camera.setMaximumSize(360, 203)
        self.camera.setAlignment(QtCore.Qt.AlignCenter)
        bottom.addWidget(self.camera)
        self.motion = pg.PlotWidget(title="Live motion · change in mean I/Q")
        self.motion.setBackground(None)
        self.motion.setMinimumHeight(130)
        self.motion.setMaximumHeight(205)
        self.motion.addLegend()
        self.motion.getAxis("left").setTicks([[]])
        self.motion.getAxis("bottom").setLabel("Time before latest sample", units="s")
        bottom.addWidget(self.motion, 1)
        self.details = QtWidgets.QGroupBox("Radio details")
        self.details.setCheckable(True)
        self.details.setChecked(False)
        self.details_layout = QtWidgets.QVBoxLayout(self.details)
        self.details.toggled.connect(self.toggle_details)
        bottom.addWidget(self.details, 1)
        controls = QtWidgets.QVBoxLayout()
        button("Note  N", self.note, controls)
        self.no_camera = button(
            "Continue without camera", self.disable_camera.emit, controls
        )
        self.interrupt_button = button(
            "Simulate radio loss", self.interrupt_requested.emit, controls
        )
        controls.addStretch()
        bottom.addLayout(controls)
        layout.addLayout(bottom, 1)
        self.notice = label()
        layout.addWidget(self.notice)
        self.shortcuts = []
        for keys, callback in (
            (["Space", "PgDown", "Right"], self.primary_action),
            (["R", "PgUp", "Left"], lambda: self.secondary_action(0)),
            (["S"], lambda: self.secondary_action(1)),
            (["Esc"], lambda: self.secondary_action(2)),
            (["E"], self.edit_queue),
            (["N"], self.note),
            (["Ctrl+W"], self.close_requested.emit),
        ):
            for key in keys:
                shortcut = QtGui.QShortcut(QtGui.QKeySequence(key), self)
                shortcut.setContext(QtCore.Qt.WidgetWithChildrenShortcut)
                shortcut.setAutoRepeat(False)
                shortcut.activated.connect(callback)
                self.shortcuts.append(shortcut)
        self.timer = QtCore.QTimer(self)
        self.timer.setInterval(50)
        self.timer.timeout.connect(self.tick)

    def attach(self, runner) -> None:
        """Attach inputs after background startup succeeded."""
        self.runner = runner
        self.queue_signature = None
        self.preview_ns = 0
        self.opened_at = time.monotonic()
        self.camera.setText(
            "Waiting for camera" if runner.video is not None else "Camera off"
        )
        self.motion.clear()
        self.motion_curves.clear()
        live = hasattr(runner.radio, "state")
        self.motion.setVisible(live)
        self.details.setVisible(live)
        self.toggle_details(self.details.isChecked())
        if len(QtWidgets.QApplication.screens()) > 1:
            self.performer.present()
            self.window().activateWindow()
        self.interrupt_button.setVisible(hasattr(runner.radio, "interrupt"))
        self.timer.start()

    def detach(self) -> None:
        """Release presentation references after the runner has stopped."""
        self.timer.stop()
        self.performer.hide()
        self.runner = None
        self.snapshot = None
        if self.dashboard is not None:
            self.details_layout.removeWidget(self.dashboard.panel.widget)
            self.dashboard.panel.widget.deleteLater()
            self.dashboard = None

    def render(self, snapshot: Snapshot) -> None:
        """Render immutable view models from the engine's queued signal."""
        self.snapshot = snapshot
        view = self.view = console_view(snapshot)
        self.heading.setText(
            f"{view.participant} · {view.session_id} · {view.accepted} accepted · {view.resolved}/{view.planned} resolved"
        )
        self.health.setText(
            " &nbsp; ".join(
                f'<span style="color:{STATUS_COLORS.get(level, "#6c7686")}">● {html.escape(name)}: {html.escape(detail)}</span>'
                for name, level, detail in view.health
            )
        )
        self.banner.setText(view.fault or view.blocking or "")
        self.phase.setText(view.phase.upper())
        self.phase.setStyleSheet(f"color: {PHASE_COLORS.get(view.phase, '#6c7686')}")
        self.title.setText(view.title)
        self.meta.setText(view.meta)
        self.setup.setText(view.setup_change or view.setup)
        self.instruction.setText(view.instruction)
        self.phase_timing.setText(
            " · ".join(
                f"{name} {seconds:g} s"
                for name, seconds in zip(
                    ("Countdown", "Action", "Recovery"),
                    view.phase_durations,
                    strict=True,
                )
                if seconds > 0
            )
        )
        self.no_camera.setEnabled(snapshot.runtime.video.level != "off")
        if snapshot.runtime.video.level == "off":
            self.camera.setText("Camera off")
        primary = view.primary
        self.primary.setVisible(primary is not None)
        if primary is not None:
            self.primary.setText(f"{primary.label}  {primary.key}")
            self.primary.setEnabled(primary.enabled)
        for widget, model in zip(self.secondary, view.secondary, strict=True):
            widget.setEnabled(model.enabled)
        self.edit_button.setEnabled(view.can_edit_plan)
        if view.review:
            review = view.review
            coverage = " · ".join(f"{r}: {c:.0%}" for r, c in review.coverage)
            confirmed = (
                f" · confirmed at {review.confirmed_after_s:.2f} s"
                if review.confirmed_after_s is not None
                else ""
            )
            self.review.setText(
                f"{review.outcome.capitalize()} · {review.duration_s:.1f} s{confirmed}\n"
                + ("Measuring coverage…" if review.measuring else coverage)
                + "\n"
                + "; ".join(filter(None, [review.reason, *review.warnings]))
            )
        else:
            self.review.clear()
        self.notice.setText(view.message)
        signature = tuple(
            (r.trial, r.title, r.repetition, r.status, r.stage, r.attempts)
            for r in view.queue
        )
        if signature != self.queue_signature:
            self.queue_signature = signature
            self.queue.clear()
            group = None
            stage = None
            for row in view.queue:
                if row.stage != stage:
                    stage = row.stage
                    group = QtWidgets.QTreeWidgetItem(self.queue, ["", stage])
                    group.setExpanded(row.status in ("current", "pending"))
                item = QtWidgets.QTreeWidgetItem(
                    group,
                    [str(row.trial), f"{row.title} · r{row.repetition}", row.status],
                )
                if row.setup_change:
                    item.setToolTip(1, row.setup_change)
                if row.status == "current":
                    group.setExpanded(True)
                    self.queue.setCurrentItem(item)
                    self.queue.scrollToItem(item)
        self.performer.render(performer_view(snapshot))
        self.tick()

    def primary_action(self) -> None:
        """Send the current primary command, if allowed."""
        if (
            self.runner
            and self.view
            and self.view.primary
            and self.view.primary.enabled
        ):
            self.runner.submit(self.view.primary.command())

    def secondary_action(self, index: int) -> None:
        """Send a retry, skip, or abort command, if allowed."""
        if self.runner and self.view and self.view.secondary[index].enabled:
            self.runner.submit(self.view.secondary[index].command())

    def edit_queue(self) -> None:
        """Submit a versioned queue revision from a local draft."""
        if not self.snapshot or not self.runner or not self.view.can_edit_plan:
            return
        dialog = QueueEditor(self.snapshot.state, self)
        if dialog.exec() == QtWidgets.QDialog.Accepted and dialog.draft.changed:
            self.runner.submit(
                RevisePlan(dialog.revision, dialog.reason.text().strip())
            )

    def note(self) -> None:
        """Attach an operator note through the engine."""
        if not self.runner:
            return
        text, ok = QtWidgets.QInputDialog.getMultiLineText(self, "Session note", "Note")
        if ok and text.strip():
            self.runner.submit(AddNote(text.strip()))

    def toggle_details(self, visible: bool) -> None:
        """Create the existing radio dashboard only when it is requested."""
        if (
            visible
            and self.dashboard is None
            and self.runner
            and hasattr(self.runner.radio, "state")
        ):
            try:
                from fall_detection.apps.common.live import LiveDashboard

                self.dashboard = LiveDashboard(self.runner.radio, fps=10)
                self.details_layout.addWidget(self.dashboard.panel.widget)
            except Exception as exc:  # noqa: BLE001 - Qt boundary
                self.notice.setText(f"Radio details: {exc}")
        if self.dashboard:
            self.dashboard.panel.widget.setVisible(visible)

    def tick(self) -> None:
        """Animate deadlines and input previews without advancing the engine."""
        if self.view:
            remaining = (
                max(0, (self.view.deadline_ns - time.monotonic_ns()) / 1e9)
                if self.view.deadline_ns
                else None
            )
            self.phase_bar.setFormat(
                f"{self.view.phase.capitalize()} · {math.ceil(remaining)} s"
                if remaining is not None
                else self.view.phase.capitalize()
            )
            duration = (
                (self.view.deadline_ns - self.view.phase_started_ns) / 1e9
                if self.view.deadline_ns and self.view.phase_started_ns
                else 0
            )
            self.phase_bar.setValue(
                int(1000 * max(0, min(1, 1 - remaining / duration)))
                if duration and remaining is not None
                else 0
            )
        if not self.runner:
            return
        now = time.monotonic()
        elapsed = int(now - self.opened_at)
        self.elapsed.setText(
            f"{elapsed // 3600:02d}:{elapsed // 60 % 60:02d}:{elapsed % 60:02d}"
        )
        try:
            if self.motion.isVisible() and now - self.last_motion_at >= 0.25:
                self.last_motion_at = now
                self.refresh_motion()
            if self.runner.video is not None and self.no_camera.isEnabled():
                frame = self.runner.video.latest_preview(self.preview_ns)
                if frame:
                    self.preview_ns = frame.observed_ns
                    image = QtGui.QImage(
                        frame.rgb,
                        frame.width,
                        frame.height,
                        frame.width * 3,
                        QtGui.QImage.Format_RGB888,
                    ).copy()
                    self.camera.setPixmap(
                        QtGui.QPixmap.fromImage(image).scaled(
                            self.camera.size(),
                            QtCore.Qt.KeepAspectRatio,
                            QtCore.Qt.SmoothTransformation,
                        )
                    )
            if self.dashboard and self.details.isChecked():
                self.dashboard.refresh()
        except Exception as exc:  # noqa: BLE001 - input preview cannot break controls
            self.notice.setText(str(exc))

    def refresh_motion(self) -> None:
        """Draw bounded scalar traces from the existing rolling receiver buffers."""
        if self.runner is None or not self.runner.radio.preview_ready:
            return
        for index, (name, buffer) in enumerate(
            self.runner.radio.state.receiver_buffers.items()
        ):
            curve = self.motion_curves.get(name)
            if curve is None:
                curve = self.motion.plot(pen=pg.intColor(index, hues=4), name=name)
                self.motion_curves[name] = curve
            current = buffer.monitor_snapshot(seconds=3, max_points=150)
            if len(current.timestamps) < 2:
                curve.clear()
                continue
            time_s = np.asarray(current.timestamps[1:]) - current.timestamps[-1]
            motion = np.hypot(np.diff(current.mean_i), np.diff(current.mean_q))
            curve.setData(time_s, motion)
