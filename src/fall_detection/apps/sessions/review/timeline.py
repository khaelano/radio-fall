"""Linked CSI plots, phase cues, cursor, and draggable movement marks."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets

from ..widgets import PHASE_COLORS

COLORS = ("#3375bc", "#e39b36", "#16865d", "#ad67bd")


class Timeline(QtWidgets.QWidget):
    """Inspect one attempt on a common time axis, in seconds from its start."""

    cursor_changed = QtCore.Signal(float)
    mark_changed = QtCore.Signal(str, float)

    def __init__(self) -> None:
        super().__init__()
        self.duration = 0.0
        self.data = None
        self.regions = []
        layout = QtWidgets.QVBoxLayout(self)
        self.motion = pg.PlotWidget(title="Motion · change in mean log magnitude")
        self.motion.addLegend()
        self.amplitude = pg.PlotWidget(title="CSI magnitude · reported slot index")
        self.rssi = pg.PlotWidget(title="RSSI (dBm)")
        self.coverage = pg.PlotWidget(title="Packet presence · 100 ms bins")
        self.plots = [self.motion, self.amplitude, self.rssi, self.coverage]
        for plot in self.plots:
            plot.setBackground(None)
            plot.showGrid(x=True, y=True, alpha=0.15)
            plot.setLabel("bottom", "Time from attempt start", units="s")
            layout.addWidget(plot)
            if plot is not self.motion:
                plot.setXLink(self.motion)
        self.cursor = pg.InfiniteLine(
            0, angle=90, movable=True, pen=pg.mkPen("#db4968", width=2)
        )
        self.cursor.sigPositionChangeFinished.connect(
            lambda: self.seek(self.cursor.value())
        )
        self.motion.addItem(self.cursor)
        self.marks = {}
        for name, color in (("onset", "#16865d"), ("end", "#c04f4f")):
            mark = pg.InfiniteLine(
                0,
                angle=90,
                movable=True,
                pen=pg.mkPen(color, width=2, style=QtCore.Qt.DashLine),
                label=name,
            )
            mark.hide()
            mark.sigPositionChangeFinished.connect(
                lambda line, n=name: self.mark_changed.emit(n, float(line.value()))
            )
            self.motion.addItem(mark)
            self.marks[name] = mark
        self.motion.scene().sigMouseClicked.connect(self.clicked)

    def clear_data(self) -> None:
        """Clear signal items while keeping cursor and mark objects attached."""
        for plot in self.plots:
            plot.clear()
        self.motion.addItem(self.cursor)
        for mark in self.marks.values():
            self.motion.addItem(mark)
            mark.hide()
        self.regions = []

    def render(self, data: dict, receiver: str, attempt, review) -> None:
        """Draw summarized traces and recorded cue intervals."""
        self.data = data
        self.clear_data()
        self.duration = max(0.01, (data["end_ns"] - data["start_ns"]) / 1e9)
        for index, (name, values) in enumerate(data["receivers"].items()):
            self.motion.plot(
                values["time"],
                values["motion"],
                pen=pg.mkPen(COLORS[index % 4], width=1.3),
                name=name,
            )
        values = data["receivers"].get(receiver)
        if values is not None and values["amplitude"].size:
            image = pg.ImageItem(axisOrder="row-major")
            image.setImage(np.nan_to_num(values["amplitude"]), autoLevels=True)
            image.setColorMap(pg.colormap.get("viridis"))
            times = values["time"]
            image.setRect(
                QtCore.QRectF(
                    float(times[0]),
                    0,
                    max(0.001, float(times[-1] - times[0])),
                    values["amplitude"].shape[0],
                )
            )
            self.amplitude.addItem(image)
            self.rssi.plot(times, values["rssi"], pen=COLORS[0])
        for index, (name, values) in enumerate(data["receivers"].items()):
            time = values["coverage_time"]
            self.coverage.plot(
                time,
                index + 0.7 * values["coverage"],
                pen=pg.mkPen(COLORS[index % 4], width=2),
            )
        self.coverage.getAxis("left").setTicks(
            [[(i, name) for i, name in enumerate(data["receivers"])]]
        )
        for index, (phase, start) in enumerate(attempt.phases):
            end = (
                attempt.phases[index + 1][1]
                if index + 1 < len(attempt.phases)
                else attempt.ended_ns
            )
            if end is None:
                continue
            color = pg.mkColor(PHASE_COLORS[phase])
            color.setAlpha(30)
            for plot in self.plots:
                region = pg.LinearRegionItem(
                    [
                        (start - attempt.started_ns) / 1e9,
                        (end - attempt.started_ns) / 1e9,
                    ],
                    movable=False,
                    brush=color,
                    pen=pg.mkPen(None),
                )
                region.setZValue(-10)
                plot.addItem(region)
                self.regions.append(region)
        if attempt.action_confirmed_ns is not None:
            self.motion.addItem(
                pg.InfiniteLine(
                    (attempt.action_confirmed_ns - attempt.started_ns) / 1e9,
                    pen=pg.mkPen("#b98119", style=QtCore.Qt.DotLine),
                    label="confirmed",
                )
            )
        self.motion.setXRange(0, self.duration, padding=0.01)
        self.cursor.setBounds((0, self.duration))
        self.set_marks(review.onset_ns, review.end_ns, attempt.started_ns)
        self.seek(0)

    def set_marks(
        self, onset_ns: int | None, end_ns: int | None, origin_ns: int
    ) -> None:
        """Update marks after autosave or undo without reloading traces."""
        for name, value in (("onset", onset_ns), ("end", end_ns)):
            mark = self.marks[name]
            mark.setVisible(value is not None)
            if value is not None:
                mark.setBounds((0, self.duration))
                mark.setValue((value - origin_ns) / 1e9)

    def seek(self, seconds: float) -> None:
        """Move the shared cursor and request the matching video observation."""
        seconds = min(self.duration, max(0, seconds))
        self.cursor.setValue(seconds)
        self.cursor_changed.emit(seconds)

    def clicked(self, event) -> None:
        """Click a signal to seek the video and cursor."""
        if (
            event.button() == QtCore.Qt.LeftButton
            and self.motion.sceneBoundingRect().contains(event.scenePos())
        ):
            point = self.motion.plotItem.vb.mapSceneToView(event.scenePos())
            self.seek(point.x())
