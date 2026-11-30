"""End to end with the simulated radio: record, close, seal, review, analyse."""

from __future__ import annotations

import time

from fall_detection.analysis.session_frames import load_analysis_session
from fall_detection.protocol.loader import protocol_from_mapping
from fall_detection.recording.engine import Accept, ConfirmAction, StartTrial
from fall_detection.recording.layout import DataPaths, SessionMetadata
from fall_detection.recording.library import scan, seal
from fall_detection.recording.plan import initial_plan
from fall_detection.recording.runner import (
    NewSession,
    Runner,
    simulated_radio_factory,
    wait_until,
)


def _quick_protocol():
    return protocol_from_mapping(
        {
            "schema_version": 1,
            "protocol_id": "quick",
            "title": "Quick",
            "defaults": {
                "countdown_seconds": 0.3,
                "action_seconds": 1.5,
                "recovery_seconds": 0.3,
            },
            "blocks": [
                {
                    "id": "fall",
                    "title": "Falls",
                    "scenarios": [
                        {
                            "id": "stand-fall",
                            "activity_label": "stand_to_fall",
                            "title": "Stand then fall",
                            "instruction": "Fall.",
                            "repetitions": 2,
                        }
                    ],
                }
            ],
        }
    )


def test_simulated_session_records_seals_and_loads(tmp_path):
    paths = DataPaths(tmp_path / "data" / "raw" / "sessions")
    protocol = _quick_protocol()
    snapshots = []
    runner = Runner.create(
        NewSession(
            paths.sessions,
            protocol,
            None,
            tuple(initial_plan(protocol)),
            SessionMetadata("sim"),
        ),
        simulated_radio_factory(),
        snapshots.append,
    )
    try:
        runner.start()
        assert wait_until(lambda: snapshots and StartTrial in snapshots[-1].allowed, 5)
        time.sleep(0.5)
        runner.submit(StartTrial())
        assert wait_until(lambda: ConfirmAction in snapshots[-1].allowed, 5)
        time.sleep(0.5)
        runner.submit(ConfirmAction())
        assert wait_until(lambda: Accept in snapshots[-1].allowed, 5)
        runner.submit(Accept())
        assert wait_until(lambda: snapshots[-1].state.resolved, 5)
    finally:
        runner.close()
    state = snapshots[-1].state
    assert state.attempts[0].decision == "accepted"
    assert set(state.attempts[0].quality["coverage"]) == {
        "rx-1",
        "rx-2",
        "rx-3",
        "rx-4",
    }
    [entry] = scan(paths)
    assert entry.form == "paused" and entry.accepted == 1
    archive = seal(paths, entry.session_id)
    session = load_analysis_session(archive, paths.frames(entry.session_id))
    row = session.attempts.iloc[0]
    assert row["status"] == "accepted" and row["activity_label"] == "stand_to_fall"
    assert sorted(row["receiver_ids"]) == ["rx-1", "rx-2", "rx-3", "rx-4"]
    packets = session.packets(row["attempt_key"], "rx-1", ["phase", "is_sensing"])
    assert packets.num_rows > 100
    assert set(packets.column("phase").to_pylist()) >= {"action", "resting"}
    assert all(packets.column("is_sensing").to_pylist())


def _run_until_crash(sessions_dir, ready):
    from fall_detection.recording.plan import continuous_protocol

    protocol = continuous_protocol(0.6, 10)
    snapshots = []
    runner = Runner.create(
        NewSession(
            sessions_dir,
            protocol,
            None,
            tuple(initial_plan(protocol)),
            SessionMetadata("sim-crash"),
            continuous=True,
        ),
        simulated_radio_factory(),
        snapshots.append,
    )
    runner.start()
    if not wait_until(
        lambda: (
            snapshots
            and len(snapshots[-1].state.resolved) >= 5
            and snapshots[-1].state.active_attempt is not None
        ),
        15,
    ):
        raise RuntimeError("simulation did not reach trial six")
    ready.send(runner.root)
    ready.close()
    time.sleep(30)


def test_simulated_crash_resume_preserves_journals_and_seals(tmp_path):
    import multiprocessing

    from fall_detection.recording.reader import open_recorded
    from fall_detection.recording.review import AttemptReview, ReviewStore

    paths = DataPaths(tmp_path / "data/raw/sessions")
    ctx = multiprocessing.get_context("spawn")
    waiting, ready = ctx.Pipe(duplex=False)
    worker = ctx.Process(target=_run_until_crash, args=(paths.sessions, ready))
    worker.start()
    ready.close()
    try:
        assert waiting.poll(20), "simulator did not reach the crash point"
        root = waiting.recv()
    finally:
        worker.kill()
        worker.join(5)
        waiting.close()
    assert not worker.is_alive()
    crashed = open_recorded(root)
    assert crashed.state.active_attempt is not None
    prior_journals = {
        journal: journal.read_bytes()
        for journal in root.glob("transport/gateway/*/envelopes.bin")
    }
    assert prior_journals
    interrupted = load_analysis_session(root, tmp_path / "crash-frames")
    assert interrupted.attempts.iloc[-1].status == "incomplete"
    assert interrupted.windows[crashed.state.active_attempt.key][1] is not None
    snapshots = []
    runner = Runner.resume(root, simulated_radio_factory(), snapshots.append)
    try:
        runner.start()
        assert wait_until(lambda: snapshots and snapshots[-1].state.complete, 15)
    finally:
        runner.close()
    assert all(
        path.read_bytes() == contents for path, contents in prior_journals.items()
    )
    resolved = snapshots[-1].state
    assert len(resolved.resolved) == 10
    assert any(attempt.outcome == "incomplete" for attempt in resolved.attempts)
    assert (
        len(list(root.glob("transport/gateway/*/envelopes.bin")))
        == len(prior_journals) + 1
    )
    archive = seal(paths, root.name)
    store = ReviewStore.for_session(paths, root.name)
    key = resolved.attempts[0].key
    store.save(
        store.load().with_attempt(key, AttemptReview(label="verified")), base_revision=0
    )
    analysis = load_analysis_session(archive, paths.frames(root.name))
    assert analysis.attempts.status.eq("accepted").sum() == 10
    assert analysis.attempts.iloc[0].activity_label == "verified"
    assert analysis.packets(key, "rx-1").num_rows > 0
