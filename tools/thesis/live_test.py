"""Live-test console: one window runs the whole live test.

Like the collection app, it has an operator console and a performer screen
(full screen on a second display). On opening it starts:

1. ``scrcpy``, which feeds the phone camera into the v4l2loopback device;
2. the CSI detector (``csi-live --headless --backend cpu``, threshold 0.5, no
   calibration) and the camera detector.

When both publish windows, the operator runs the 24 trials of
``configs/collection/live_test.json``: Start trial → countdown → action →
recovery → the windows of both systems are checked → Accept or Invalid
(repeat). Markers go to ``trials.jsonl`` in both run directories, exactly as
``cue_trials.py`` writes them. Scores are never shown, so accepting a trial
cannot depend on the outcome; the console shows only whether each detector
delivers windows and each receiver's coverage.

Closing the window (or the last accepted trial) stops both detectors with
SIGINT so they close their files, then scrcpy. Their output goes to
``data/experiments/live-test/<time>/`` (``csi.log``, ``camera.log``,
``scrcpy.log``).

Before the first run after boot, create the camera device once::

    sudo modprobe v4l2loopback video_nr=10 card_label=phone exclusive_caps=1

Run from the repository root::

    uv run --no-sync python tools/thesis/live_test.py

Then annotate the onsets into ``onsets.csv`` in the CSI run directory shown
at the end and run ``tools/thesis/live_analysis.py`` with no options. A
restart begins a new session from the first trial.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cue_trials import PROTOCOL, Markers, check
from PySide6 import QtCore, QtGui, QtWidgets

from fall_detection.analysis.live_test import PREDICTIONS
from fall_detection.apps.common.qt import qt_application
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

DETECTOR_RUNS = ROOT / "data/experiments/detector"
CAMERA_RUNS = ROOT / "data/experiments/camera"
LOGS = ROOT / "data/experiments/live-test"
CSI_MODEL = "pcspec_gru-6s"
MINIMUM_COVERAGE = 0.7
STALE_S = 3.0
"""A detector whose newest window is older than this counts as stalled."""
STOP_WAIT_S = 30.0
TICK_MS = 20


# ----------------------------------------------------------------- processes


def runs(folder: Path, pattern: str) -> set[Path]:
    """Run directories matching ``pattern`` that exist now."""
    return {path for path in folder.glob(pattern) if path.is_dir()}


def start(command: list[str], log: Path) -> subprocess.Popen:
    """Start ``command`` in its own process group, its output going to ``log``."""
    handle = log.open("w")
    return subprocess.Popen(
        command,
        cwd=ROOT,
        stdin=subprocess.DEVNULL,
        stdout=handle,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )


def stop(process: subprocess.Popen | None) -> None:
    """Stop ``process`` with SIGINT, escalating to SIGTERM and SIGKILL."""
    if process is None or process.poll() is not None:
        return
    for sig, wait in (
        (signal.SIGINT, STOP_WAIT_S),
        (signal.SIGTERM, 5.0),
        (signal.SIGKILL, 5.0),
    ):
        try:
            os.killpg(process.pid, sig)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue


def log_tail(log: Path, lines: int = 12) -> str:
    """The last lines of a program's log."""
    if not log.is_file():
        return ""
    return "\n".join(log.read_text(errors="replace").splitlines()[-lines:])


def last_row(path: Path) -> dict | None:
    """The newest complete row of a ``predictions.jsonl``."""
    try:
        with path.open("rb") as stream:
            stream.seek(0, os.SEEK_END)
            size = stream.tell()
            stream.seek(max(0, size - 8192))
            tail = stream.read().decode(errors="replace")
    except OSError:
        return None
    for line in reversed(tail.splitlines()):
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return None


class Detector:
    """One detector process, its run directory and its delivery status."""

    def __init__(self, name: str, folder: Path, pattern: str, log: Path) -> None:
        self.name = name
        self.folder = folder
        self.pattern = pattern
        self.log = log
        self.before = runs(folder, pattern)
        self.process: subprocess.Popen | None = None
        self.run: Path | None = None

    def launch(self, command: list[str]) -> None:
        """Start the process; its run directory is the first new one."""
        self.process = start(command, self.log)

    def poll(self) -> tuple[str, str, list[float]]:
        """``(level, text, coverage)`` for the status panel; no scores."""
        if self.process is None:
            return "off", "not started", []
        if self.process.poll() is not None:
            return "error", f"stopped (exit {self.process.returncode})", []
        if self.run is None:
            new = sorted(runs(self.folder, self.pattern) - self.before)
            self.run = new[-1] if new else None
        row = None if self.run is None else last_row(self.run / PREDICTIONS)
        if row is None:
            return "warn", "starting…", []
        age = time.monotonic_ns() - int(row["published_ns"])
        coverage = [float(value) for value in row.get("coverage") or []]
        if age > STALE_S * 1e9:
            return "error", f"no window for {age / 1e9:.0f} s", coverage
        if row.get("state") != "score":
            return "warn", "windows unknown (low coverage)", coverage
        return "ok", "delivering windows", coverage

    @property
    def ready(self) -> bool:
        """The detector runs and has published at least one window."""
        return (
            self.poll()[0] in ("ok", "warn")
            and self.run is not None
            and (
                (self.run / PREDICTIONS).is_file()
                and (self.run / PREDICTIONS).stat().st_size > 0
            )
        )


# ------------------------------------------------------------------- console


class LiveTestConsole(QtWidgets.QWidget):
    """Operator console of the live test."""

    def __init__(self, args: argparse.Namespace) -> None:
        super().__init__()
        self.args = args
        self.setWindowTitle("Live test")
        self.resize(1100, 760)
        self.protocol = load_protocol(PROTOCOL)
        self.trials = list(self.protocol.trials)
        self.accepted: set[int] = set()
        self.attempts: dict[int, int] = {}
        self.index = 0  # position in self.trials of the current trial
        self.phase = "starting"  # starting/ready/countdown/action/recovery/
        # checking/review/complete/stopping
        self.deadline_ns: int | None = None
        self.started: dict | None = None
        self.ended: dict | None = None
        self.markers: Markers | None = None
        self.checking: Future | None = None
        self.pool = ThreadPoolExecutor(max_workers=2)
        self.performer = PerformerWindow()
        self.stopped = threading.Event()
        self.closing = False

        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        self.logs = LOGS / stamp
        self.logs.mkdir(parents=True, exist_ok=True)
        if not (LOGS / ".gitignore").exists():
            (LOGS / ".gitignore").write_text("*\n")
        self.scrcpy: subprocess.Popen | None = None
        self.csi = Detector(
            "CSI detector", DETECTOR_RUNS, "native-20*", self.logs / "csi.log"
        )
        self.camera = Detector(
            "Camera detector", CAMERA_RUNS, "camera-20*", self.logs / "camera.log"
        )

        self.build()
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.timer.start(TICK_MS)
        self.status_timer = QtCore.QTimer(self)
        self.status_timer.timeout.connect(self.refresh_status)
        self.status_timer.start(500)
        QtCore.QTimer.singleShot(100, self.launch)

    # ------------------------------------------------------------- layout

    def build(self) -> None:
        """Lay out the console."""
        layout = QtWidgets.QVBoxLayout(self)
        top = QtWidgets.QHBoxLayout()
        top.addWidget(label("Live test", size=20, bold=True), 1)
        self.elapsed = label(muted=True)
        top.addWidget(self.elapsed)
        button("Performer screen", self.performer.present, top)
        self.end_button = button("End session", self.close, top)
        layout.addLayout(top)

        status, status_layout = panel()
        status_layout.addWidget(label("Detectors", size=12, bold=True))
        self.status_labels = {}
        for key in ("scrcpy", "csi", "camera"):
            line = label()
            line.setTextFormat(QtCore.Qt.RichText)
            status_layout.addWidget(line)
            self.status_labels[key] = line
        layout.addWidget(status)

        body = QtWidgets.QHBoxLayout()
        current, current_layout = panel()
        self.trial_heading = label(size=13, bold=True, muted=True)
        self.phase_word = label("STARTING", size=40, bold=True)
        self.remaining = label(size=30, bold=True)
        self.scenario_title = label(size=16, bold=True)
        self.instruction = label(size=14)
        self.setup = label(size=13, bold=True)
        self.message = label(size=12)
        self.message.setTextFormat(QtCore.Qt.RichText)
        for widget in (
            self.trial_heading,
            self.phase_word,
            self.remaining,
            self.scenario_title,
            self.setup,
            self.instruction,
            self.message,
        ):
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
        body.addWidget(current, 3)

        listing, listing_layout = panel()
        listing_layout.addWidget(label("Trials", size=12, bold=True))
        self.table = QtWidgets.QTableWidget(len(self.trials), 3)
        self.table.setHorizontalHeaderLabels(["Scenario", "Attempts", "Status"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QtWidgets.QHeaderView.Stretch)
        for row, trial in enumerate(self.trials):
            self.table.setItem(
                row,
                0,
                QtWidgets.QTableWidgetItem(f"{trial.ordinal}. {trial.scenario.title}"),
            )
            self.table.setItem(row, 1, QtWidgets.QTableWidgetItem("0"))
            self.table.setItem(row, 2, QtWidgets.QTableWidgetItem("waiting"))
        listing_layout.addWidget(self.table)
        body.addWidget(listing, 2)
        layout.addLayout(body, 1)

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
        """Start scrcpy and both detectors."""
        if not Path(self.args.device).exists():
            self.fatal(
                f"{self.args.device} does not exist. Create it once after boot:<br>"
                "<code>sudo modprobe v4l2loopback video_nr=10 card_label=phone "
                "exclusive_caps=1</code>"
            )
            return
        if not self.args.no_scrcpy:
            self.scrcpy = start(
                [
                    "scrcpy",
                    f"--v4l2-sink={self.args.device}",
                    "--no-video-playback",
                    "--max-size=1280",
                ],
                self.logs / "scrcpy.log",
            )
            QtCore.QTimer.singleShot(4000, self.launch_detectors)
        else:
            self.launch_detectors()

    def launch_detectors(self) -> None:
        """Start the detectors once the camera feed runs."""
        if self.scrcpy is not None and self.scrcpy.poll() is not None:
            self.fatal(
                "scrcpy stopped. Is the phone connected with USB debugging on?",
                self.logs / "scrcpy.log",
            )
            return
        self.csi.launch(
            [
                sys.executable,
                "-m",
                "fall_detection.apps.live",
                "--headless",
                "--backend",
                "cpu",
                "--models",
                CSI_MODEL,
            ]
        )
        self.camera.launch(
            [
                sys.executable,
                "-m",
                "fall_detection.apps.camera",
                "--device",
                self.args.device,
            ]
        )
        self.launched = time.monotonic()

    def fatal(self, text: str, log: Path | None = None) -> None:
        """Show a startup failure; the session cannot begin."""
        self.phase = "fault"
        tail = log_tail(log) if log else ""
        detail = f"<pre>{tail}</pre>" if tail else ""
        self.message.setText(
            f"<b style='color:{status_color(self, 'error')}'>{text}</b>{detail}"
        )
        self.render()

    def refresh_status(self) -> None:
        """Update the detector lines; begin the session once both run."""

        def line(name: str, level: str, text: str, coverage: list[float]) -> str:
            color = status_color(self, level)
            parts = [f"<b>{name}</b>: <span style='color:{color}'>{text}</span>"]
            if coverage:
                cells = []
                for i, value in enumerate(coverage, 1):
                    ok = value >= MINIMUM_COVERAGE
                    tone = status_color(self, "ok" if ok else "error")
                    tag = f"R{i} " if len(coverage) > 1 else ""
                    cells.append(f"<span style='color:{tone}'>{tag}{value:.0%}</span>")
                parts.append("coverage " + "  ".join(cells))
            return "  ·  ".join(parts)

        if self.scrcpy is None:
            scrcpy = (
                ("off", "not used") if self.args.no_scrcpy else ("warn", "starting…")
            )
        elif self.scrcpy.poll() is None:
            scrcpy = ("ok", "phone camera feed running")
        else:
            scrcpy = ("error", f"stopped (exit {self.scrcpy.returncode})")
        self.status_labels["scrcpy"].setText(line("scrcpy", *scrcpy, []))
        for key, detector in (("csi", self.csi), ("camera", self.camera)):
            self.status_labels[key].setText(line(detector.name, *detector.poll()))

        if self.phase == "starting" and self.csi.process is not None:
            for detector in (self.csi, self.camera):
                if detector.process.poll() is not None:
                    self.fatal(
                        f"The {detector.name.lower()} stopped while starting.",
                        detector.log,
                    )
                    return
            if self.csi.ready and self.camera.ready:
                self.begin_session()
            elif time.monotonic() - self.launched > self.args.start_timeout:
                late = [d for d in (self.csi, self.camera) if not d.ready]
                self.fatal(
                    f"The {late[0].name.lower()} published no window within "
                    f"{self.args.start_timeout:.0f} s.",
                    late[0].log,
                )

    def begin_session(self) -> None:
        """Write the session marker and wait for the first trial."""
        self.markers = Markers([self.csi.run, self.camera.run])
        self.markers.write(
            "session_started",
            protocol_id=self.protocol.protocol_id,
            protocol_sha256=hashlib.sha256(PROTOCOL.read_bytes()).hexdigest(),
            participant=self.args.participant,
            unknown="ignore",
            rule="centre",
            systems={"csi": str(self.csi.run), "camera": str(self.camera.run)},
        )
        self.phase = "ready"
        self.message.setText("Both detectors run. Press <b>Start trial</b>.")
        self.render()

    # ------------------------------------------------------------- trials

    @property
    def trial(self):
        """The current protocol trial."""
        return self.trials[self.index]

    def start_trial(self) -> None:
        """Begin the countdown of the current trial."""
        if self.phase != "ready":
            return
        self.attempts[self.trial.ordinal] = self.attempts.get(self.trial.ordinal, 0) + 1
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
        """Advance timed phases and finish background checks."""
        now = time.monotonic_ns()
        scenario = self.trial.scenario if self.index < len(self.trials) else None
        if self.deadline_ns is not None and now >= self.deadline_ns:
            if self.phase == "countdown":
                expected = (
                    "fall" if scenario.activity_label.endswith("_fall") else "non_fall"
                )
                self.started = self.markers.write(
                    "trial_started",
                    trial=self.trial.ordinal,
                    attempt=self.attempts[self.trial.ordinal],
                    scenario_id=scenario.id,
                    activity_label=scenario.activity_label,
                    expected=expected,
                )
                self.enter("action", scenario.action_seconds)
            elif self.phase == "action":
                self.ended = self.markers.write(
                    "trial_ended",
                    trial=self.trial.ordinal,
                    attempt=self.attempts[self.trial.ordinal],
                )
                self.enter("recovery", scenario.recovery_seconds)
            elif self.phase == "recovery":
                self.enter("checking")
                self.start_check()
        if (
            self.phase == "checking"
            and self.checking is not None
            and self.checking.done()
        ):
            self.finish_check()
        self.update_clock()

    def start_check(self) -> None:
        """Check both systems' windows of the trial in the background."""
        window = {
            "trial": self.trial.ordinal,
            "attempt": self.attempts[self.trial.ordinal],
            "start_ns": self.started["host_monotonic_ns"],
            "end_ns": self.ended["host_monotonic_ns"],
            "status": "open",
            "target": int(self.trial.scenario.activity_label.endswith("_fall")),
        }
        options = SimpleNamespace(timeout=15.0, rule="centre", unknown="ignore")

        def run() -> list[tuple[str, bool, str]]:
            results = []
            for name, detector, model in (
                ("CSI", self.csi, CSI_MODEL),
                ("camera", self.camera, None),
            ):
                ok, text = check(detector.run, model, window, options)
                results.append((name, ok, text))
            return results

        self.checking = self.pool.submit(run)

    def finish_check(self) -> None:
        """Invalidate a trial without usable windows, else ask the operator."""
        results = self.checking.result()
        self.checking = None
        problems = [f"no usable {name} window" for name, ok, _ in results if not ok]
        if problems:
            reason = "; ".join(problems)
            self.markers.write(
                "trial_invalid",
                trial=self.trial.ordinal,
                attempt=self.attempts[self.trial.ordinal],
                reason=reason,
            )
            self.message.setText(
                f"<b style='color:{status_color(self, 'error')}'>Invalid: {reason}. "
                "Repeat the trial.</b>"
            )
            self.enter("ready")
            return
        self.message.setText(
            "Windows received from both systems. Was the movement performed as "
            "cued? <b>Accept</b> or <b>Invalid, repeat</b>."
        )
        self.enter("review")

    def accept_trial(self) -> None:
        """Accept the attempt and move to the next trial."""
        if self.phase != "review":
            return
        self.markers.write(
            "trial_accepted",
            trial=self.trial.ordinal,
            attempt=self.attempts[self.trial.ordinal],
        )
        self.accepted.add(self.trial.ordinal)
        self.message.setText("")
        if self.index + 1 < len(self.trials):
            self.index += 1
            self.enter("ready")
        else:
            self.markers.write("session_ended")
            self.enter("complete")
            self.message.setText(
                "All trials accepted. Press <b>End session</b> to stop the detectors."
            )

    def invalid_trial(self) -> None:
        """Mark the attempt invalid; the same trial is repeated."""
        if self.phase != "review":
            return
        self.markers.write(
            "trial_invalid",
            trial=self.trial.ordinal,
            attempt=self.attempts[self.trial.ordinal],
            reason="operator",
        )
        self.message.setText("Marked invalid. Repeat the trial.")
        self.enter("ready")

    # ------------------------------------------------------------- display

    def render(self) -> None:
        """Show the current trial and phase on both screens."""
        done = self.phase == "complete"
        trial = None if done or self.phase in ("starting", "fault") else self.trial
        words = {
            "starting": "STARTING",
            "fault": "PROBLEM",
            "ready": "WAIT",
            "countdown": "GET READY",
            "action": "GO",
            "recovery": "HOLD STILL",
            "checking": "WAIT",
            "review": "WAIT",
            "complete": "DONE",
            "stopping": "STOPPING",
        }
        tones = {
            "countdown": "warn",
            "action": "ok",
            "recovery": "info",
            "fault": "error",
            "complete": "ok",
        }
        word = words.get(self.phase, "WAIT")
        self.phase_word.setText(word)
        self.phase_word.setStyleSheet(
            f"color: {status_color(self, tones.get(self.phase, 'off'))}"
        )
        if trial is not None:
            attempt = self.attempts.get(trial.ordinal, 0)
            if self.phase == "ready":
                attempt += 1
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
            attempts = self.attempts.get(item.ordinal, 0)
            if item.ordinal in self.accepted:
                status = "accepted"
            elif row == self.index and self.phase not in ("starting", "fault"):
                status = "current"
            else:
                status = "waiting"
            self.table.item(row, 1).setText(str(attempts))
            self.table.item(row, 2).setText(status)
        self.performer.render(
            PerformerView(
                phase=self.phase if self.phase in tones else "waiting",
                word=word,
                title=trial.scenario.title if trial else "",
                instruction=trial.scenario.instruction if trial else "",
                deadline_ns=self.deadline_ns,
                setup_change=setup_text(trial.scenario) if trial else None,
            )
        )
        self.update_clock()

    def update_clock(self) -> None:
        """Remaining phase time and session time."""
        if self.deadline_ns is not None:
            left = max(0.0, (self.deadline_ns - time.monotonic_ns()) / 1e9)
            self.remaining.setText(f"{left:.0f} s" if left >= 0.5 else "0 s")
            self.remaining.setVisible(True)
        else:
            self.remaining.setVisible(False)
        minutes, seconds = divmod(int(time.monotonic() - self.began), 60)
        self.elapsed.setText(f"{minutes}:{seconds:02d}")

    # ------------------------------------------------------------- closing

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        """Confirm, then stop the detectors in order before closing."""
        if self.stopped.is_set():
            self.performer.close()
            event.accept()
            return
        event.ignore()
        if self.closing:
            return
        if self.phase in ("countdown", "action", "recovery", "checking"):
            QtWidgets.QMessageBox.information(
                self, "Live test", "Wait until the current trial has finished."
            )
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
                return
            if self.markers is not None:
                self.markers.write("session_paused", trial=self.trial.ordinal)
        self.closing = True
        self.timer.stop()
        self.enter("stopping")
        self.message.setText("Stopping the detectors, please wait…")

        def shut_down() -> None:
            stop(self.camera.process)
            stop(self.csi.process)
            stop(self.scrcpy)
            self.stopped.set()

        threading.Thread(target=shut_down, daemon=True).start()
        self.close_timer = QtCore.QTimer(self)
        self.close_timer.timeout.connect(self.close_when_stopped)
        self.close_timer.start(200)

    def close_when_stopped(self) -> None:
        """Close once every process has stopped; report the session folders."""
        if not self.stopped.is_set():
            return
        self.close_timer.stop()
        self.pool.shutdown(wait=False)
        if self.markers is not None:
            print(
                "Session saved:",
                f"  CSI:    {self.csi.run.relative_to(ROOT)}",
                f"  Camera: {self.camera.run.relative_to(ROOT)}",
                "",
                "Next: put onsets.csv in the CSI folder above, then run",
                "  uv run --no-sync python tools/thesis/live_analysis.py",
                sep="\n",
                flush=True,
            )
            QtWidgets.QMessageBox.information(
                self,
                "Session saved",
                f"CSI: {self.csi.run.relative_to(ROOT)}\n"
                f"Camera: {self.camera.run.relative_to(ROOT)}\n\n"
                "Next: put onsets.csv in the CSI folder, then run "
                "tools/thesis/live_analysis.py.",
            )
        self.close()


def main() -> int:
    """Open the live-test console."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--participant", default="S5", help="default: S5")
    parser.add_argument("--device", default="/dev/video10", help="camera device")
    parser.add_argument(
        "--no-scrcpy",
        action="store_true",
        help="the camera device is already fed (scrcpy started by hand)",
    )
    parser.add_argument(
        "--start-timeout",
        type=float,
        default=180.0,
        help="seconds each detector may take to publish its first window",
    )
    parser.add_argument("--dark", action="store_true", help="dark theme")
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
