"""Live-test console: the CSI detector, its readings and the trials in one window.

The window runs the CSI fall detector in-process (``pcspec_gru-6s``, CPU,
threshold 0.5, no calibration) and shows:

- the phone camera feed, recorded for documentation and onset annotation;
- the CSI amplitude stream of the four receivers and the latest window;
- the fall score over time, the current prediction and each trial's result;
- the current trial: scenario, instruction, equipment, phase and time left.

A performer screen (full screen on a second display) shows the cues only.
The operator runs the 24 trials of ``configs/collection/live_test.json``:
Start trial → countdown → action → recovery → the trial's CSI windows are
decided → Accept, or Invalid to repeat it. Markers go to ``trials.jsonl`` as
the cue tool writes them.

Each session gets one folder, ``data/experiments/live-test/<time>/``:
``video.avi`` (frame index and host times drawn into each frame),
``video_frames.csv``, ``trials.jsonl``, ``session.json`` (which names the CSI
run directory) and ``scrcpy.log``. A camera that stalls or stops is reopened
into ``video-2.avi``, … with the frame index continuing in the same
``video_frames.csv``, so the video stays on the CSI clock. After the session, annotate the fall onsets into
``onsets.csv`` in that folder and run ``tools/thesis/live_analysis.py`` with no
options.

If scrcpy already feeds the camera device it is used as is; otherwise the
window starts it with the phone camera as source. Before the first run after
boot, create the camera device once::

    sudo modprobe v4l2loopback video_nr=10 card_label=phone exclusive_caps=1

Run from the repository root::

    uv run --no-sync python tools/thesis/live_test.py
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import queue
import signal
import subprocess
import sys
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import polars as pl
import pyqtgraph as pg
from cue_trials import PROTOCOL, Markers, window_seconds
from PySide6 import QtCore, QtGui, QtWidgets

from fall_detection.analysis.live_test import (
    PREDICTIONS,
    assign_windows,
    decide_trials,
    read_predictions,
)
from fall_detection.apps.camera.detector import Capture
from fall_detection.apps.common.qt import qt_application
from fall_detection.apps.live.app import parser as csi_parser
from fall_detection.apps.live.detection import build_config, new_backend
from fall_detection.apps.live.detection_view import DetectionView
from fall_detection.apps.sessions.console.performer import PerformerWindow
from fall_detection.apps.sessions.widgets import (
    apply_theme,
    button,
    label,
    panel,
    status_color,
)
from fall_detection.protocol.loader import load_protocol
from fall_detection.recording.views import PerformerView, setup_text

SESSIONS = ROOT / "data/experiments/live-test"
CSI_MODEL = "pcspec_gru-6s"
THRESHOLD = 0.5
CHECK_TIMEOUT_S = 15.0
SCRCPY_STOP_S = 5.0
# A camera that gives no frame this long is closed and opened again.
CAMERA_STALL_S = 3.0
CAMERA_FIRST_FRAME_S = 10.0
SCRCPY_RETRY_S = 5.0
TICK_MS = 20
DETECTION_TICK_MS = 40
WORDS = {
    "starting": "STARTING",
    "fault": "PROBLEM",
    "ready": "WAIT",
    "countdown": "GET READY",
    "action": "GO",
    "recovery": "HOLD STILL",
    "checking": "WAIT",
    "review": "WAIT",
    "complete": "DONE",
}
TONES = {
    "countdown": "warn",
    "action": "ok",
    "recovery": "info",
    "fault": "error",
    "complete": "ok",
}


def scrcpy_running(device: str) -> bool:
    """Whether a scrcpy process already writes to ``device``."""
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            command = (entry / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        program = Path(command[0].decode(errors="replace")).name if command else ""
        if program == "scrcpy" and f"--v4l2-sink={device}".encode() in command:
            return True
    return False


def decide(run: Path, trial: dict) -> dict | None:
    """Wait for a trial's CSI windows and decide it, as the analysis does.

    Returns:
        The decided trial (``score``, ``predicted``, ``valid``, window
        counts), or ``None`` when no window covering the trial arrives.
    """
    path = run / PREDICTIONS
    deadline = time.monotonic() + CHECK_TIMEOUT_S
    while True:
        if path.is_file():
            predictions = read_predictions(path, CSI_MODEL)
            if predictions.height:
                half = int(window_seconds(CSI_MODEL) / 2 * 1e9)
                # Windows centred before the trial end have ended by end + half.
                if predictions["end_ns"].max() >= trial["end_ns"] + half:
                    break
        if time.monotonic() > deadline:
            return None
        time.sleep(0.25)
    attempts = pl.DataFrame([trial]).with_columns(
        pl.col("start_ns", "end_ns").cast(pl.Int64)
    )
    windows = assign_windows(predictions, attempts, rule="centre")
    return decide_trials(windows, attempts, unknown="ignore").row(0, named=True)


class LiveTestConsole(QtWidgets.QWidget):
    """Operator console of the live test."""

    def __init__(self, args: argparse.Namespace) -> None:
        super().__init__()
        self.args = args
        self.setWindowTitle("Live test")
        self.resize(1500, 950)
        self.protocol = load_protocol(PROTOCOL)
        self.trials = list(self.protocol.trials)
        self.accepted: set[int] = set()
        self.attempts: dict[int, int] = {}
        self.results: dict[int, dict] = {}
        self.index = 0
        self.phase = "starting"
        self.deadline_ns: int | None = None
        self.started: dict | None = None
        self.ended: dict | None = None
        self.markers: Markers | None = None
        self.checking: Future | None = None
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.performer = PerformerWindow()
        self.closing = False
        self.launched: float | None = None
        self.camera_line = ""

        self.session = SESSIONS / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.session.mkdir(parents=True, exist_ok=True)
        if not (SESSIONS / ".gitignore").exists():
            (SESSIONS / ".gitignore").write_text("*\n")
        self.scrcpy: subprocess.Popen | None = None
        self.capture: Capture | None = None
        self.camera_since = 0.0
        self.camera_counts: list[tuple[float, int]] = []
        # Recovery: the next free frame index, the video files with frames,
        # and the camera gaps as [last frame ns, first frame ns or None].
        self.next_frame = 0
        self.video_files = 0
        self.camera_gaps: list[list[int | None]] = []
        self.scrcpy_tried = 0.0
        self.camera_opened_ns = 0

        csi_args = ["--backend", "cpu", "--models", CSI_MODEL]
        csi_args += ["--threshold", str(THRESHOLD)]
        if args.replay_capture:
            # A capture lasts seconds; loop it for a whole dry run.
            csi_args += [
                "--replay-capture",
                str(args.replay_capture),
                "--replay-repeat",
            ]
        self.csi_args = csi_parser().parse_args(csi_args)
        self.csi_run: Path | None = None
        self.detection = DetectionView(self.csi_args, backend_factory=new_backend)

        self.build()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)
        self.detection_timer = QtCore.QTimer(self)
        self.detection_timer.timeout.connect(self.tick_detection)
        self.detection_timer.start(DETECTION_TICK_MS)
        self.status_timer = QtCore.QTimer(self)
        self.status_timer.timeout.connect(self.refresh_status)
        self.status_timer.start(500)
        QtCore.QTimer.singleShot(100, self.launch)

    # ------------------------------------------------------------- layout

    def build(self) -> None:
        """Lay out the console."""
        layout = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(label("Live test", size=20, bold=True))
        self.clock = label(size=16, bold=True)
        top.addWidget(self.clock)
        top.addStretch(1)
        self.elapsed = label(muted=True)
        top.addWidget(self.elapsed)
        button("Performer screen", self.performer.present, top)
        button("End session", self.close, top)
        layout.addLayout(top)
        self.status_line = label()
        self.status_line.setTextFormat(QtCore.Qt.RichText)
        layout.addWidget(self.status_line)

        columns = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        left = QtWidgets.QSplitter(QtCore.Qt.Vertical)

        camera, camera_layout = panel()
        self.viewfinder = QtWidgets.QLabel("Waiting for the camera…")
        self.viewfinder.setAlignment(QtCore.Qt.AlignCenter)
        self.viewfinder.setMinimumSize(320, 180)
        # Ignored: the label takes the space it gets instead of growing to its
        # pixmap, which would enlarge the window at every frame.
        self.viewfinder.setSizePolicy(
            QtWidgets.QSizePolicy.Ignored, QtWidgets.QSizePolicy.Ignored
        )
        self.viewfinder.setStyleSheet("background: black; color: #bbbbbb;")
        camera_layout.addWidget(self.viewfinder, 1)
        left.addWidget(camera)

        current, current_layout = panel()
        self.trial_heading = label(size=12, bold=True, muted=True)
        row = QtWidgets.QHBoxLayout()
        self.phase_word = label("STARTING", size=34, bold=True)
        self.remaining = label(size=34, bold=True)
        self.remaining.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        row.addWidget(self.phase_word, 1)
        row.addWidget(self.remaining)
        self.scenario_title = label(size=15, bold=True)
        self.setup = label(size=12, bold=True)
        self.instruction = label(size=13)
        self.message = label(size=12)
        self.message.setTextFormat(QtCore.Qt.RichText)
        current_layout.addWidget(self.trial_heading)
        current_layout.addLayout(row)
        for widget in (self.scenario_title, self.setup, self.instruction, self.message):
            current_layout.addWidget(widget)
        current_layout.addStretch()
        buttons = QtWidgets.QHBoxLayout()
        self.start_button = button(
            "Start trial  (Space)", self.start_trial, buttons, primary=True
        )
        self.accept_button = button(
            "Accept  (A)", self.accept_trial, buttons, primary=True
        )
        self.invalid_button = button(
            "Invalid, repeat  (X)", self.invalid_trial, buttons
        )
        for widget in (self.start_button, self.accept_button, self.invalid_button):
            # Space must only start a trial, never press a focused button.
            widget.setFocusPolicy(QtCore.Qt.NoFocus)
        current_layout.addLayout(buttons)
        left.addWidget(current)

        listing, listing_layout = panel()
        self.table = QtWidgets.QTableWidget(len(self.trials), 5)
        self.table.setHorizontalHeaderLabels(
            ["Scenario", "Attempts", "Status", "Prediction", "Max score"]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        self.table.setFocusPolicy(QtCore.Qt.NoFocus)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for row_index, trial in enumerate(self.trials):
            values = [
                f"{trial.ordinal}. {trial.scenario.title}",
                "0",
                "waiting",
                "",
                "",
            ]
            for column, value in enumerate(values):
                self.table.setItem(row_index, column, QtWidgets.QTableWidgetItem(value))
        listing_layout.addWidget(self.table)
        left.addWidget(listing)
        left.setSizes([420, 300, 230])
        columns.addWidget(left)

        right = QtWidgets.QWidget()
        right_layout = QtWidgets.QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        self.prediction = label("CSI: waiting", size=22, bold=True)
        self.prediction.setAlignment(QtCore.Qt.AlignCenter)
        right_layout.addWidget(self.prediction)
        # The calibration controls of csi-live do not belong in the live test,
        # and the prediction label above replaces its verdict banner.
        self.detection.verdict_banner.hide()
        bar = self.detection.calibration_bar
        for position in range(bar.count()):
            widget = bar.itemAt(position).widget()
            if widget is not None:
                widget.hide()
        right_layout.addWidget(self.detection.widget, 1)
        columns.addWidget(right)
        columns.setSizes([600, 900])
        layout.addWidget(columns, 1)

        for key, slot in (
            (QtCore.Qt.Key_Space, self.start_trial),
            (QtCore.Qt.Key_A, self.accept_trial),
            (QtCore.Qt.Key_X, self.invalid_trial),
        ):
            QtGui.QShortcut(QtGui.QKeySequence(key), self, activated=slot)
        self.began = time.monotonic()
        self.render()

    # ------------------------------------------------------------- startup

    def launch(self) -> None:
        """Start the camera feed and the CSI detector."""
        if self.args.camera_source is None:
            device = self.args.device
            if not Path(device).exists():
                self.fatal(
                    f"{device} does not exist. Create it once after boot:<br>"
                    "<code>sudo modprobe v4l2loopback video_nr=10 "
                    "card_label=phone exclusive_caps=1</code>"
                )
                return
            if not scrcpy_running(device):
                self.start_scrcpy()
        self.camera_since = time.monotonic()
        try:
            config = build_config(self.csi_args)
            self.csi_run = Path(config["output_dir"])
            # The detector creates its run directory, but not the folder above.
            self.csi_run.parent.mkdir(parents=True, exist_ok=True)
            self.detection.start(config)
        except (RuntimeError, ValueError, OSError, KeyError) as exc:
            self.fatal(f"The CSI detector did not start: {exc}")
            return
        self.detection.plot.addItem(
            pg.InfiniteLine(
                pos=THRESHOLD,
                angle=0,
                pen=pg.mkPen((200, 60, 60), style=QtCore.Qt.DashLine),
            )
        )
        self.launched = time.monotonic()

    def start_scrcpy(self) -> None:
        """Start scrcpy feeding the phone camera into the camera device."""
        self.scrcpy_tried = time.monotonic()
        with (self.session / "scrcpy.log").open("a") as log:
            self.scrcpy = subprocess.Popen(
                [
                    "scrcpy",
                    "--video-source=camera",
                    f"--camera-id={self.args.camera_id}",
                    f"--camera-fps={self.args.camera_fps}",
                    "--max-size=1280",
                    f"--v4l2-sink={self.args.device}",
                    "--no-video-playback",
                ],
                cwd=ROOT,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )

    def watch_camera(self) -> None:
        """Open the camera, and open it again after it stops or stalls.

        Runs every status tick. Before the first picture a stopped scrcpy or
        a camera without a picture for 30 s is fatal. Afterwards a lost
        camera is closed, scrcpy is restarted when it no longer runs, and the
        camera is reopened into the next ``video-<n>.avi``. Frame indices
        continue in the one ``video_frames.csv`` and every frame keeps its
        host monotonic time, so the recording stays aligned with the CSI
        windows; the gap is logged as ``camera_lost`` / ``camera_resumed``.
        """
        capture = self.capture
        if capture is not None:
            if self.camera_lost() and capture.first_ns is not None:
                self.camera_gaps[-1][1] = capture.first_ns
                self.mark("camera_resumed", video=capture.video_name)
            if capture.last_ns is None:
                last_ns, limit = self.camera_opened_ns, CAMERA_FIRST_FRAME_S
            else:
                last_ns, limit = capture.last_ns, CAMERA_STALL_S
            stalled = time.monotonic_ns() - last_ns > limit * 1e9
            if capture.is_alive() and not stalled:
                return
            capture.stopping.set()
            if capture.is_alive():
                return  # a blocked read returns within the device timeout
            if capture.frames:
                self.camera_gaps.append([capture.last_ns, None])
                reason = "stalled" if stalled else "stopped"
                if capture.error is not None:
                    reason = f"{reason}: {capture.error}"
                self.mark("camera_lost", reason=reason, video=capture.video_name)
            self.next_frame = capture.first_frame + capture.frames
            self.video_files += capture.frames > 0
            self.capture = None
        recovering = self.next_frame > 0
        if self.args.camera_source is None:
            stopped = self.scrcpy is not None and self.scrcpy.poll() is not None
            if stopped and not recovering:
                self.fatal(
                    "scrcpy stopped. Is the phone connected with USB debugging on?",
                    self.session / "scrcpy.log",
                )
                return
            if (
                recovering
                and (stopped or self.scrcpy is None)
                and time.monotonic() - self.scrcpy_tried >= SCRCPY_RETRY_S
                and not scrcpy_running(self.args.device)
            ):
                self.start_scrcpy()
        options = SimpleNamespace(
            device=None if self.args.camera_source else self.args.device,
            source=self.args.camera_source,
            width=None,
            height=None,
            no_record=False,
        )
        number = self.video_files + 1
        name = "video.avi" if number == 1 else f"video-{number}.avi"
        try:
            capture = Capture(
                options, self.session, video_name=name, first_frame=self.next_frame
            )
        except RuntimeError:
            if not recovering and time.monotonic() - self.camera_since > 30:
                self.fatal("The camera gives no picture after 30 s.")
            return
        capture.start()
        self.capture = capture
        self.camera_opened_ns = time.monotonic_ns()

    def camera_lost(self) -> bool:
        """Whether the newest camera gap is still open."""
        return bool(self.camera_gaps) and self.camera_gaps[-1][1] is None

    def mark(self, event: str, **fields) -> None:
        """Write a marker once the session has begun."""
        if self.markers is not None:
            self.markers.write(event, **fields)

    def camera_gap(self, start_ns: int, end_ns: int) -> bool:
        """Whether the camera recorded nothing for part of an interval."""
        return any(
            lost < end_ns and (resumed is None or resumed > start_ns)
            for lost, resumed in self.camera_gaps
        )

    def fatal(self, text: str, log: Path | None = None) -> None:
        """Show a startup failure; the session cannot begin."""
        self.phase = "fault"
        tail = ""
        if log is not None and log.is_file():
            tail = "\n".join(log.read_text(errors="replace").splitlines()[-10:])
        detail = f"<pre>{tail}</pre>" if tail else ""
        self.message.setText(
            f"<b style='color:{status_color(self, 'error')}'>{text}</b>{detail}"
        )
        self.render()

    def csi_ready(self) -> bool:
        """The CSI detector has published at least one window."""
        path = None if self.csi_run is None else self.csi_run / PREDICTIONS
        return path is not None and path.is_file() and path.stat().st_size > 0

    def refresh_status(self) -> None:
        """Camera rate and scrcpy state; begin the session once both run."""
        if self.phase == "fault":
            return
        self.watch_camera()
        if self.phase == "fault":
            return
        parts = []
        if self.scrcpy is not None:
            alive = self.scrcpy.poll() is None
            tone = status_color(self, "ok" if alive else "error")
            parts.append(
                f"scrcpy: <span style='color:{tone}'>"
                f"{'running' if alive else 'stopped'}</span>"
            )
        if self.capture is not None:
            now = time.monotonic()
            self.camera_counts.append((now, self.capture.frames))
            self.camera_counts = [c for c in self.camera_counts if now - c[0] <= 3]
            (t0, f0), (t1, f1) = self.camera_counts[0], self.camera_counts[-1]
            rate = (f1 - f0) / (t1 - t0) if t1 > t0 else 0.0
            alive = self.capture.is_alive() and (rate > 0 or t1 - t0 < 1)
            tone = status_color(self, "ok" if alive else "error")
            parts.append(
                f"camera: <span style='color:{tone}'>"
                f"{'recording' if alive else 'no frames'} · {rate:.0f} fps</span>"
            )
        elif self.camera_gaps:
            tone = status_color(self, "error")
            parts.append(f"camera: <span style='color:{tone}'>reconnecting…</span>")
        else:
            parts.append("camera: waiting…")
        if len(self.camera_gaps) and not self.camera_lost():
            count = len(self.camera_gaps)
            parts.append(f"{count} camera reconnect{'s' * (count > 1)}")
        self.camera_line = " &nbsp;·&nbsp; ".join(parts)
        if self.phase != "starting" or self.launched is None:
            return
        error = json.loads(self.detection.backend.health()).get("error")
        if error:
            self.fatal(f"The CSI detector stopped: {error}")
            return
        if self.capture is not None and self.csi_ready():
            self.begin_session()
        elif time.monotonic() - self.launched > self.args.start_timeout:
            self.fatal(
                f"The CSI detector published no window within "
                f"{self.args.start_timeout:.0f} s. Check the gateway and the "
                "receivers."
            )

    def begin_session(self) -> None:
        """Write the session description and markers; wait for trial 1."""
        self.markers = Markers([self.csi_run, self.session])
        (self.session / "session.json").write_text(
            json.dumps(
                {
                    "csi_run": os.path.relpath(self.csi_run, ROOT),
                    "csi_model": CSI_MODEL,
                    "threshold": THRESHOLD,
                    "participant": self.args.participant,
                    "protocol_id": self.protocol.protocol_id,
                    "camera": str(self.args.camera_source or self.args.device),
                },
                indent=2,
            )
            + "\n"
        )
        self.markers.write(
            "session_started",
            protocol_id=self.protocol.protocol_id,
            protocol_sha256=hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
            participant=self.args.participant,
            unknown="ignore",
            rule="centre",
            systems={"csi": str(self.csi_run)},
        )
        self.phase = "ready"
        self.message.setText(
            "The detector and the camera run. Press <b>Start trial</b>."
        )
        self.render()

    # ------------------------------------------------------------- trials

    @property
    def trial(self):
        """The current protocol trial."""
        return self.trials[self.index]

    def attempt(self) -> int:
        """The current attempt number of the current trial."""
        return self.attempts.get(self.trial.ordinal, 0)

    def start_trial(self) -> None:
        """Begin the countdown of the current trial."""
        if self.phase != "ready":
            return
        self.attempts[self.trial.ordinal] = self.attempt() + 1
        self.message.setText("")
        self.enter("countdown", self.trial.scenario.countdown_seconds)

    def enter(self, phase: str, seconds: float | None = None) -> None:
        """Switch phase, with a deadline when it is timed."""
        self.phase = phase
        self.deadline_ns = (
            None if seconds is None else time.monotonic_ns() + int(seconds * 1e9)
        )
        self.render()

    def tick(self) -> None:
        """Advance timed phases, show the camera and finish checks."""
        now = time.monotonic_ns()
        scenario = self.trial.scenario
        if self.deadline_ns is not None and now >= self.deadline_ns:
            if self.phase == "countdown":
                expected = (
                    "fall" if scenario.activity_label.endswith("_fall") else "non_fall"
                )
                self.started = self.markers.write(
                    "trial_started",
                    trial=self.trial.ordinal,
                    attempt=self.attempt(),
                    scenario_id=scenario.id,
                    activity_label=scenario.activity_label,
                    expected=expected,
                )
                self.enter("action", scenario.action_seconds)
            elif self.phase == "action":
                self.ended = self.markers.write(
                    "trial_ended", trial=self.trial.ordinal, attempt=self.attempt()
                )
                self.mark_region()
                self.enter("recovery", scenario.recovery_seconds)
            elif self.phase == "recovery":
                self.enter("checking")
                self.start_check()
        checked = self.checking is not None and self.checking.done()
        if self.phase == "checking" and checked:
            self.finish_check()
        self.show_frame()
        self.update_clock()

    def tick_detection(self) -> None:
        """Poll the CSI detector and show its newest prediction."""
        if not self.detection.running:
            return
        try:
            status = self.detection.tick()
        except (RuntimeError, ValueError, OSError, KeyError) as exc:
            status = str(exc)
        self.status_line.setText(f"CSI: {status} &nbsp;·&nbsp; {self.camera_line}")
        row = self.detection._latest.get(CSI_MODEL)
        if row is None:
            return
        age = time.monotonic_ns() - int(row.get("end_ns") or 0)
        score = row.get("score")
        if score is None or age > self.detection.maximum_age_ns:
            text, tone = "CSI: unknown (low coverage)", "off"
        elif score >= THRESHOLD:
            text, tone = f"CSI: FALL  ·  score {score:.2f}", "error"
        else:
            text, tone = f"CSI: no fall  ·  score {score:.2f}", "ok"
        self.prediction.setText(text)
        self.prediction.setStyleSheet(f"color: {status_color(self, tone)}")

    def mark_region(self) -> None:
        """Shade the finished action interval on the score plot."""
        origin = self.detection._origin_ns
        if origin is None:
            return
        start = (self.started["host_monotonic_ns"] - origin) / 1e9
        end = (self.ended["host_monotonic_ns"] - origin) / 1e9
        fall = self.trial.scenario.activity_label.endswith("_fall")
        colour = (220, 60, 60, 45) if fall else (60, 120, 220, 45)
        region = pg.LinearRegionItem(
            values=(start, end), movable=False, brush=pg.mkBrush(colour)
        )
        region.setZValue(-10)
        self.detection.plot.addItem(region)

    def start_check(self) -> None:
        """Decide the trial from its CSI windows in the background."""
        window = {
            "trial": self.trial.ordinal,
            "attempt": self.attempt(),
            "start_ns": self.started["host_monotonic_ns"],
            "end_ns": self.ended["host_monotonic_ns"],
            "status": "open",
            "target": int(self.trial.scenario.activity_label.endswith("_fall")),
        }
        self.checking = self.pool.submit(decide, self.csi_run, window)

    def finish_check(self) -> None:
        """Show the trial's prediction; a trial without usable windows repeats."""
        decided = self.checking.result()
        self.checking = None
        if decided is None or not decided["valid"]:
            reason = (
                "no CSI window arrived"
                if decided is None
                else "no usable CSI window (coverage below 70 %)"
            )
            self.markers.write(
                "trial_invalid",
                trial=self.trial.ordinal,
                attempt=self.attempt(),
                reason=reason,
            )
            self.message.setText(
                f"<b style='color:{status_color(self, 'error')}'>Invalid: {reason}. "
                "Repeat the trial.</b>"
            )
            self.enter("ready")
            return
        self.results[self.trial.ordinal] = decided
        predicted = "FALL" if decided["predicted"] else "NO FALL"
        expected = "FALL" if decided["target"] else "NO FALL"
        correct = decided["predicted"] == decided["target"]
        tone = status_color(self, "ok" if correct else "error")
        warning = ""
        start_ns = self.started["host_monotonic_ns"]
        if self.camera_gap(start_ns, time.monotonic_ns()):
            warning = (
                f"<br><b style='color:{status_color(self, 'error')}'>The camera "
                "recorded nothing for part of this attempt: no video for its "
                "onset. Mark it invalid to repeat it.</b>"
            )
        self.message.setText(
            f"Prediction: <b style='color:{tone}'>{predicted}</b> "
            f"(max score {decided['score']:.2f}) · expected {expected} · "
            f"{decided['usable_windows']} windows.<br>"
            "Was the movement performed as cued? <b>Accept</b> or "
            f"<b>Invalid, repeat</b>.{warning}"
        )
        self.enter("review")

    def accept_trial(self) -> None:
        """Accept the attempt and move to the next trial."""
        if self.phase != "review":
            return
        self.markers.write(
            "trial_accepted", trial=self.trial.ordinal, attempt=self.attempt()
        )
        self.accepted.add(self.trial.ordinal)
        self.message.setText("")
        if self.index + 1 < len(self.trials):
            self.index += 1
            self.enter("ready")
        else:
            self.markers.write("session_ended")
            self.enter("complete")
            self.message.setText("All trials accepted. Press <b>End session</b>.")

    def invalid_trial(self) -> None:
        """Mark the attempt invalid; the same trial is repeated."""
        if self.phase != "review":
            return
        self.markers.write(
            "trial_invalid",
            trial=self.trial.ordinal,
            attempt=self.attempt(),
            reason="operator",
        )
        self.results.pop(self.trial.ordinal, None)
        self.message.setText("Marked invalid. Repeat the trial.")
        self.enter("ready")

    # ------------------------------------------------------------- display

    def show_frame(self) -> None:
        """Show the newest camera frame in the viewfinder."""
        if self.capture is None:
            return
        try:
            _, _, image = self.capture.latest.get_nowait()
        except queue.Empty:
            return
        height, width = image.shape[:2]
        picture = QtGui.QImage(
            image.data, width, height, image.strides[0], QtGui.QImage.Format_BGR888
        )
        self.viewfinder.setPixmap(
            QtGui.QPixmap.fromImage(picture).scaled(
                self.viewfinder.size(),
                QtCore.Qt.KeepAspectRatio,
                QtCore.Qt.FastTransformation,
            )
        )

    def render(self) -> None:
        """Show the current trial and phase on both screens."""
        done = self.phase == "complete"
        trial = None if done or self.phase in ("starting", "fault") else self.trial
        word = WORDS.get(self.phase, "WAIT")
        self.phase_word.setText(word)
        self.phase_word.setStyleSheet(
            f"color: {status_color(self, TONES.get(self.phase, 'off'))}"
        )
        if trial is not None:
            attempt = self.attempt() + (1 if self.phase == "ready" else 0)
            self.trial_heading.setText(
                f"Trial {trial.ordinal} of {len(self.trials)} · attempt {attempt} · "
                f"{len(self.accepted)} accepted"
            )
            self.scenario_title.setText(trial.scenario.title)
            self.instruction.setText(trial.scenario.instruction)
            self.setup.setText(setup_text(trial.scenario))
        else:
            self.trial_heading.setText(
                f"{len(self.accepted)} of {len(self.trials)} trials accepted"
            )
            for widget in (self.scenario_title, self.instruction, self.setup):
                widget.setText("")
        self.start_button.setEnabled(self.phase == "ready")
        self.accept_button.setEnabled(self.phase == "review")
        self.invalid_button.setEnabled(self.phase == "review")
        for row, item in enumerate(self.trials):
            if item.ordinal in self.accepted:
                status = "accepted"
            elif row == self.index and self.phase not in ("starting", "fault"):
                status = "current"
            else:
                status = "waiting"
            result = self.results.get(item.ordinal)
            prediction = ""
            if result is not None:
                prediction = "FALL" if result["predicted"] else "no fall"
            values = {
                1: str(self.attempts.get(item.ordinal, 0)),
                2: status,
                3: prediction,
                4: "" if result is None else f"{result['score']:.2f}",
            }
            for column, value in values.items():
                self.table.item(row, column).setText(value)
            if result is not None:
                correct = result["predicted"] == result["target"]
                colour = QtGui.QColor(status_color(self, "ok" if correct else "error"))
                self.table.item(row, 3).setForeground(colour)
        self.performer.render(
            PerformerView(
                phase=self.phase if self.phase in TONES else "waiting",
                word=word,
                title=trial.scenario.title if trial else "",
                instruction=trial.scenario.instruction if trial else "",
                deadline_ns=self.deadline_ns,
                setup_change=setup_text(trial.scenario) if trial else None,
            )
        )
        self.update_clock()

    def update_clock(self) -> None:
        """Wall-clock time, time left in the phase and session time."""
        self.clock.setText(datetime.now().strftime("%H:%M:%S"))
        if self.deadline_ns is not None:
            left = max(0.0, (self.deadline_ns - time.monotonic_ns()) / 1e9)
            self.remaining.setText(f"{left:.1f} s")
        else:
            self.remaining.setText("")
        minutes, seconds = divmod(int(time.monotonic() - self.began), 60)
        self.elapsed.setText(f"session {minutes}:{seconds:02d}")

    # ------------------------------------------------------------- closing

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Confirm, stop the detector, the recording and scrcpy, then close."""
        if self.closing:
            event.accept()
            return
        if self.phase in ("countdown", "action", "recovery", "checking"):
            QtWidgets.QMessageBox.information(
                self, "Live test", "Wait until the current trial has finished."
            )
            event.ignore()
            return
        if self.phase not in ("complete", "fault", "starting"):
            answer = QtWidgets.QMessageBox.question(
                self,
                "End session",
                f"Only {len(self.accepted)} of {len(self.trials)} trials are "
                "accepted. End the session anyway? A restart begins again "
                "from the first trial.",
            )
            if answer != QtWidgets.QMessageBox.Yes:
                event.ignore()
                return
            self.markers.write("session_paused", trial=self.trial.ordinal)
        self.closing = True
        for timer in (self.timer, self.detection_timer, self.status_timer):
            timer.stop()
        self.message.setText("Stopping, please wait…")
        QtWidgets.QApplication.processEvents()
        if self.capture is not None:
            self.capture.stopping.set()
            self.capture.join(timeout=5)
        self.detection.stop()
        if self.scrcpy is not None and self.scrcpy.poll() is None:
            os.killpg(self.scrcpy.pid, signal.SIGINT)
            try:
                self.scrcpy.wait(timeout=SCRCPY_STOP_S)
            except subprocess.TimeoutExpired:
                os.killpg(self.scrcpy.pid, signal.SIGKILL)
        self.pool.shutdown(wait=False)
        self.performer.close()
        folder = os.path.relpath(self.session, ROOT)
        print(
            f"Session folder: {folder}",
            "Next: put onsets.csv in it, then run",
            "  uv run --no-sync python tools/thesis/live_analysis.py",
            sep="\n",
            flush=True,
        )
        if self.markers is not None and not self.args.quiet:
            QtWidgets.QMessageBox.information(
                self,
                "Session saved",
                f"Session folder:\n{folder}\n\nNext: put onsets.csv in it, then "
                "run tools/thesis/live_analysis.py.",
            )
        event.accept()


def main() -> int:
    """Open the live-test console."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--participant", default="S5", help="default: S5")
    parser.add_argument("--device", default="/dev/video10", help="camera device")
    parser.add_argument(
        "--camera-id", default="2", help="phone camera for scrcpy (default: 2)"
    )
    parser.add_argument("--camera-fps", default="30", help="default: 30")
    parser.add_argument(
        "--start-timeout",
        type=float,
        default=180.0,
        help="seconds the CSI detector may take to publish its first window",
    )
    parser.add_argument("--dark", action="store_true", help="dark theme")
    test = parser.add_argument_group("dry run without the radios and the phone")
    test.add_argument(
        "--replay-capture", type=Path, help="replay a recorded native capture"
    )
    test.add_argument(
        "--camera-source", type=Path, help="a video file instead of the camera"
    )
    parser.add_argument("--quiet", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = qt_application("live test")
    apply_theme(app, args.dark)
    console = LiveTestConsole(args)
    console.show()
    console.performer.present()
    console.raise_()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
