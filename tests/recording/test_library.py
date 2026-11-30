"""Reading, listing, sealing and reviewing sessions."""

from __future__ import annotations

import json

import pytest

from fall_detection.recording.engine import Accept, ConfirmAction, StartTrial
from fall_detection.recording.layout import DataPaths, discard
from fall_detection.recording.library import scan, seal
from fall_detection.recording.reader import open_recorded
from fall_detection.recording.review import (
    AttemptReview,
    ReviewConflict,
    ReviewError,
    ReviewStore,
    effective_attempts,
)

from .conftest import SECOND, new_core


@pytest.fixture
def paths(tmp_path):
    sessions = tmp_path / "data" / "raw" / "sessions"
    sessions.mkdir(parents=True)
    return DataPaths(sessions)


def _one_accepted(paths, protocol):
    root, core = new_core(paths.sessions, protocol)
    t = 1_001 * SECOND
    core.handle(StartTrial(), t)
    core.tick(t + 5 * SECOND)
    core.handle(ConfirmAction(), t + 6 * SECOND)
    core.tick(t + 11 * SECOND)
    core.tick(t + 13 * SECOND)
    core.handle(Accept(), t + 14 * SECOND)
    return root, core


def test_derived_paths_sit_beside_the_raw_tree(paths):
    assert paths.annotations == paths.sessions.parent.parent / "annotations"
    assert paths.frames("x") == paths.sessions.parent.parent / "interim/frames/x"


def test_scan_shows_recording_then_paused_with_counts(paths, protocol):
    _root, core = _one_accepted(paths, protocol)
    [entry] = scan(paths)
    assert entry.form == "recording" and not entry.resumable
    core.writer.close()
    [entry] = scan(paths)
    assert entry.form == "paused" and entry.resumable and entry.reviewable
    assert (entry.planned, entry.accepted, entry.attempts) == (4, 1, 1)
    assert entry.participant_id == "p01"


def test_reader_sees_the_same_state_as_the_engine(paths, protocol):
    root, core = _one_accepted(paths, protocol)
    core.writer.close()
    recorded = open_recorded(root)
    assert recorded.state == core.state
    assert not recorded.recording and not recorded.torn
    assert recorded.transmitter_mac == "1a:00:00:00:00:00"
    assert recorded.nominal_rate_hz == 120


def test_seal_publishes_one_archive_and_moves_the_folder(paths, protocol):
    root, core = _one_accepted(paths, protocol)
    core.writer.close()  # crashed: the log still says the session is open
    archive = seal(paths, root.name)
    assert archive.is_file() and not root.exists()
    assert (paths.sealed_workdirs / root.name).is_dir()
    [entry] = scan(paths)
    assert entry.form == "sealed" and entry.path == archive
    sealed = open_recorded(archive)
    assert sealed.state.attempts == core.state.attempts
    assert not sealed.state.open  # sealing closed the interrupted run
    with pytest.raises(ValueError, match="already sealed"):
        seal(paths, root.name)


def test_seal_refuses_a_session_being_recorded(paths, protocol):
    root, _core = _one_accepted(paths, protocol)
    with pytest.raises(ValueError, match="being recorded"):
        seal(paths, root.name)


def test_discard_only_empty_sessions(paths, protocol):
    root, core = new_core(paths.sessions, protocol)
    core.writer.close()
    discard(paths, root.name)
    assert not root.exists() and scan(paths) == []
    root, core = _one_accepted(paths, protocol)
    core.writer.close()
    with pytest.raises(ValueError, match="without attempts"):
        discard(paths, root.name)


def test_review_saves_revisions_and_detects_conflicts(paths, protocol):
    root, core = _one_accepted(paths, protocol)
    key = core.state.attempts[0].key
    store = ReviewStore.for_session(paths, root.name)
    empty = store.load()
    assert empty.revision == 0 and empty.attempt(key).empty
    first = store.save(
        empty.with_attempt(key, AttemptReview(label="non_fall", inclusion="exclude")),
        base_revision=0,
    )
    assert first.revision == 1
    assert first.history[-1]["changes"][0]["path"].startswith(f"attempts/{key}/")
    unchanged = store.save(first, base_revision=1)
    assert unchanged.revision == 1  # nothing to save
    with pytest.raises(ReviewConflict):
        store.save(empty.with_metadata("participant_id", "p02"), base_revision=0)
    [effective] = effective_attempts(core.state.attempts, store.load())
    assert effective.label == "non_fall"
    assert effective.recorded_label == "walk_to_stand"
    assert effective.inclusion == "exclude" and effective.review_revision == 1


def test_review_rejects_malformed_files(paths):
    store = ReviewStore.for_session(paths, "20261130T000000000000Z")
    store.directory.mkdir(parents=True)
    store.path.write_text(
        json.dumps(
            {
                "schema_version": 2,
                "session_id": "20261130T000000000000Z",
                "revision": 1,
                "attempts": {"k": {"inclusion": "maybe"}},
            }
        )
    )
    with pytest.raises(ReviewError, match="inclusion"):
        store.load()
    with pytest.raises(ValueError):
        ReviewStore(paths.annotations, "../escape")
