"""Exercise the rebuilt Qt flow with real widgets and offline recording inputs."""

import os
import time
from dataclasses import replace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
pytest.importorskip("pyqtgraph")
from journal_builder import write_session
from PySide6 import QtCore, QtTest, QtWidgets

from fall_detection.apps.sessions.app import _parser
from fall_detection.apps.sessions.new_session_dialog import NewSessionDialog
from fall_detection.apps.sessions.shell import SessionsWindow
from fall_detection.protocol.loader import protocol_from_mapping
from fall_detection.recording.engine import Accept, StartTrial
from fall_detection.recording.layout import SessionMetadata
from fall_detection.recording.library import scan
from fall_detection.recording.plan import initial_plan
from fall_detection.recording.reader import open_recorded
from fall_detection.recording.review import AttemptReview
from fall_detection.recording.runner import NewSession
from fall_detection.recording.video import VideoConfig


@pytest.fixture
def app():
    application = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    quit_after_last_window = application.quitOnLastWindowClosed()
    application.setQuitOnLastWindowClosed(False)
    yield application
    QtCore.QThreadPool.globalInstance().waitForDone(10000)
    application.processEvents()
    application.setQuitOnLastWindowClosed(quit_after_last_window)


def wait(app, predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        app.processEvents()
        if predicate():
            return
        time.sleep(0.01)
    assert predicate(), "Qt operation timed out"


def quick_protocol(repetitions=2):
    return protocol_from_mapping(
        {
            "schema_version": 1,
            "protocol_id": "quick",
            "title": "Quick",
            "defaults": {
                "countdown_seconds": 0.5,
                "action_seconds": 2,
                "recovery_seconds": 0.5,
            },
            "blocks": [
                {
                    "id": "movement",
                    "title": "Movement",
                    "scenarios": [
                        {
                            "id": "sit",
                            "activity_label": "sit",
                            "title": "Sit down",
                            "instruction": "Sit down.",
                            "repetitions": repetitions,
                        }
                    ],
                }
            ],
        }
    )


@pytest.fixture
def window(app, tmp_path, monkeypatch):
    monkeypatch.setattr(
        QtWidgets.QMessageBox, "question", lambda *a, **k: QtWidgets.QMessageBox.No
    )
    window = SessionsWindow(
        _parser().parse_args(
            ["--simulate", "--sessions-dir", str(tmp_path / "data/raw/sessions")]
        )
    )
    window.show()
    wait(app, lambda: not window.library.loading)
    yield window
    if window.runner:
        window.runner.close()
        window.runner = None
    window.console.detach()
    window.review.jobs.cancel()
    window.finish_quit()
    wait(
        app,
        lambda: (
            not window.jobs.active
            and not window.review.jobs.active
            and not window.review.save_jobs.active
        ),
    )


def start(app, window, *, video=False):
    protocol = quick_protocol()
    request = NewSession(
        window.paths.sessions,
        protocol,
        None,
        tuple(initial_plan(protocol)),
        SessionMetadata("sim"),
        video=VideoConfig("test:", width=160, height=120, fps=10) if video else None,
    )
    window.start_runner(request=request)
    wait(app, lambda: window.runner is not None)
    wait(
        app,
        lambda: (
            window.console.snapshot and StartTrial in window.console.snapshot.allowed
        ),
    )


def fixture_session(paths):
    return write_session(
        paths.sessions / "20261130T000000000000Z",
        attempts=[
            {
                "trial_ordinal": 1,
                "activity_label": "sit",
                "status": "accepted",
                "started_monotonic_ns": 1_000_000_000,
                "ended_monotonic_ns": 3_000_000_000,
            }
        ],
        events=[
            {
                "kind": "phase_changed",
                "trial_ordinal": 1,
                "attempt": 1,
                "state": "countdown",
                "monotonic_ns": 1_000_000_000,
            },
            {
                "kind": "phase_changed",
                "trial_ordinal": 1,
                "attempt": 1,
                "state": "action",
                "monotonic_ns": 2_000_000_000,
            },
        ],
        frames=[
            {
                "receiver": bytes.fromhex("44bd8dd0b14c"),
                "sequence": i,
                "capture_ns": 1_000_000_000 + i * 100_000_000,
            }
            for i in range(20)
        ],
    )


def test_cancel_new_session_creates_no_folder_or_hardware(window, app):
    dialog = NewSessionDialog(window.paths, window.args, window)
    assert dialog.protocol is not None
    dialog.reject()
    assert dialog.request is None and not window.paths.sessions.exists()
    assert window.runner is None


def test_library_search_filters_rows_without_reading_again(window, app, monkeypatch):
    fixture_session(window.paths)
    window.library.refresh()
    wait(app, lambda: not window.library.loading)
    from fall_detection.apps.sessions import library_page

    monkeypatch.setattr(
        library_page, "scan", lambda *args: pytest.fail("search must not scan")
    )
    group = window.library.table.topLevelItem(0)
    window.library.search.setText("not-present")
    assert group.isHidden()
    window.library.search.setText("20261130")
    assert not group.isHidden()
    window.library.table.setCurrentItem(group.child(0))
    assert window.library.buttons["review"].isEnabled()
    assert window.library.buttons["resume"].isEnabled()


def test_console_keys_phase_views_and_responsive_close(window, app):
    start(app, window)
    console = window.console
    assert console.primary.isEnabled()
    window.activateWindow()
    console.setFocus()
    QtTest.QTest.qWait(450)
    app.processEvents()
    QtTest.QTest.keyClick(console, QtCore.Qt.Key_Space)
    wait(app, lambda: console.view.phase == "countdown")
    assert not console.primary.isEnabled()
    wait(app, lambda: console.view.phase == "action")
    QtTest.QTest.qWait(450)
    console.primary_action()
    wait(app, lambda: console.view.phase == "recovery")
    wait(app, lambda: console.view.phase == "review")
    wait(app, lambda: Accept in console.snapshot.allowed)
    console.primary_action()
    wait(app, lambda: console.view.accepted == 1)
    assert console.view.phase == "ready"
    root = window.runner.root
    ticks = []
    heartbeat = QtCore.QTimer()
    heartbeat.timeout.connect(lambda: ticks.append(True))
    heartbeat.start(1)
    window.close_session()
    wait(app, lambda: window.runner is None)
    heartbeat.stop()
    assert ticks
    assert open_recorded(root).state.attempts[0].decision == "accepted"
    assert scan(window.paths)[0].form == "paused"


def test_closing_camera_flushes_final_segment_into_log(window, app):
    start(app, window, video=True)
    window.console.primary_action()
    wait(app, lambda: window.console.view.phase == "action")
    time.sleep(0.4)
    app.processEvents()
    root = window.runner.root
    window.close_session()
    wait(app, lambda: window.runner is None)
    recorded = open_recorded(root)
    assert recorded.state.attempts[0].outcome == "incomplete"
    assert recorded.segments and recorded.segments[-1].closed
    assert recorded.segments[-1].frames > 0
    import threading

    from fall_detection.apps.sessions.review.loader import video_frame

    segment = recorded.segments[-1]
    frame = video_frame(recorded, segment.first_ns, window.paths, threading.Event())
    assert frame is not None and frame[0:2] == (160, 120)


def test_performer_falls_back_when_its_screen_is_removed(window, app):
    performer = window.console.performer
    performer.present()
    performer.display = QtWidgets.QApplication.primaryScreen()
    performer.screen_removed(performer.display)
    assert performer.display is None and not performer.isFullScreen()


def test_review_autosave_undo_and_filters_do_not_reload(window, app, monkeypatch):
    source = fixture_session(window.paths)
    window.open_review(source)
    review = window.review
    wait(app, lambda: review.attempt is not None and review.plot_data is not None)
    key = review.attempt.key
    review.change_attempt(
        AttemptReview(label="corrected", inclusion="exclude", onset_ns=1_500_000_000)
    )
    review.flush()
    wait(app, lambda: review.saved.revision == 1)
    assert review.store.load().attempt(key).label == "corrected"
    assert review.analysis.frames.source_fingerprint
    monkeypatch.setattr(
        review, "load", lambda *args: pytest.fail("filter must not load")
    )
    review.search.setText("missing")
    assert review.attempt_list.item(0).isHidden()
    review.search.clear()
    assert not review.attempt_list.item(0).isHidden()
    review.undo()
    review.flush()
    wait(app, lambda: review.saved.revision == 2)
    assert review.store.load().attempt(key).empty
    window.show_library()
    wait(app, lambda: window.pages.currentWidget() is window.library)


def test_review_conflict_preserves_local_edits_and_blocks_navigation(window, app):
    source = fixture_session(window.paths)
    window.open_review(source)
    review = window.review
    wait(app, lambda: review.document is not None and review.attempt is not None)
    key = review.attempt.key
    stored = review.store.load()
    review.store.save(
        stored.with_attempt(key, AttemptReview(notes="another window")),
        base_revision=stored.revision,
    )
    review.change_attempt(AttemptReview(notes="local unsaved"))
    review.flush()
    wait(app, lambda: review.save_error)
    assert review.document.attempt(key).notes == "local unsaved"
    assert review.store.load().attempt(key).notes == "another window"
    navigated = []
    review.leave(lambda: navigated.append(True))
    assert not navigated


def test_queue_editor_preserves_locked_trials_and_submits_revision(window, app):
    from fall_detection.apps.sessions.console.queue_editor import QueueEditor

    start(app, window)
    snapshot = window.console.snapshot
    dialog = QueueEditor(snapshot.state, window)
    dialog.draft.duplicate([0])
    dialog.reason.setText("Extra repetition")
    dialog.commit()
    assert dialog.revision.base_version == 1
    assert len(dialog.revision.trials) == 3
    assert dialog.revision.trials[1].trial > max(t.trial for t in snapshot.state.plan)
    # A local edit has not changed the live plan until the engine receives it.
    assert len(window.console.snapshot.state.plan) == 2


def test_review_keeps_edits_made_while_autosave_runs(window, app, monkeypatch):
    source = fixture_session(window.paths)
    window.open_review(source)
    review = window.review
    wait(app, lambda: review.attempt is not None)
    original = review.store.save
    import threading

    entered, release = threading.Event(), threading.Event()

    def delayed(document, *, base_revision):
        entered.set()
        assert release.wait(5)
        return original(document, base_revision=base_revision)

    monkeypatch.setattr(review.store, "save", delayed)
    review.change_attempt(AttemptReview(notes="first"))
    review.flush()
    wait(app, entered.is_set)
    review.change_attempt(
        replace(review.document.attempt(review.attempt.key), notes="second")
    )
    release.set()
    wait(app, lambda: review.saved.revision == 2)
    assert review.store.load().attempt(review.attempt.key).notes == "second"
