"""Scripted collection flows through the engine, with a controlled clock."""

from __future__ import annotations

import os

from fall_detection.recording.engine import (
    Abort,
    Accept,
    AddNote,
    Close,
    ConfirmAction,
    EngineConfig,
    HealthReport,
    InputHealth,
    RadioInterrupted,
    Retry,
    RevisePlan,
    Skip,
    StartTrial,
)
from fall_detection.recording.layout import open_session, session_state
from fall_detection.recording.log import LogWriteError, read_log
from fall_detection.recording.plan import Draft
from fall_detection.recording.state import replay

from .conftest import SECOND, FakeRadio, FakeVideo, new_core

T0 = 1_000 * SECOND


def _run_trial(core, start: int, *, confirm_after: float = 2.0) -> int:
    """Start, confirm and finish one trial; return the time recovery ended."""
    core.handle(StartTrial(), start)
    action = start + 5 * SECOND
    core.tick(action)
    confirm = action + int(confirm_after * SECOND)
    core.handle(ConfirmAction(), confirm)
    end = confirm + 5 * SECOND
    core.tick(end)
    core.tick(end + 2 * SECOND)  # coverage measured after the grace period
    return end + 2 * SECOND


def test_start_trial_happy_path_records_phases_and_accepts(tmp_path, protocol):
    root, core = new_core(tmp_path, protocol)
    later = _run_trial(core, T0 + SECOND)
    core.handle(Accept(), later)
    attempt = core.state.attempts[0]
    assert attempt.status == "accepted"
    assert attempt.phases == (
        ("countdown", T0 + SECOND),
        ("action", T0 + 6 * SECOND),
        ("recovery", T0 + 8 * SECOND),
    )
    assert attempt.ended_ns == T0 + 13 * SECOND
    assert attempt.quality["coverage"] == {"rx-1": 0.98, "rx-2": 0.97}
    assert core.state.current_trial.trial == 2
    # The log replays to exactly the engine's state.
    assert replay(read_log(root / "session.log.jsonl").events) == core.state


def test_phase_deadlines_do_not_drift_when_ticks_are_late(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.handle(ConfirmAction(), T0 + 7 * SECOND)  # rejected: still in countdown
    core.tick(T0 + 9 * SECOND)  # a late tick: countdown ended at 6 s
    attempt = core.state.active_attempt
    assert attempt.phases[-1] == ("action", T0 + 6 * SECOND)
    assert core.runtime.deadline_ns == T0 + 14 * SECOND


def test_unconfirmed_action_invalidates_the_attempt(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.tick(T0 + 30 * SECOND)
    attempt = core.state.attempts[0]
    assert attempt.outcome == "invalid"
    assert attempt.ended_ns == T0 + 14 * SECOND
    assert core.check(Accept(), T0 + 31 * SECOND) is not None
    core.handle(Retry(), T0 + 32 * SECOND)
    assert core.state.attempts[0].status == "invalid"
    assert core.check(StartTrial(), T0 + 33 * SECOND) is None


def test_abort_and_skip_resolve_without_accepting(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.handle(Abort(), T0 + 2 * SECOND)
    assert core.state.attempts[0].reason == "aborted by the operator"
    core.handle(Skip(), T0 + 3 * SECOND)
    assert core.state.resolved == {1: "skipped"}
    core.handle(Skip(), T0 + 4 * SECOND)  # skip trial 2 without any attempt
    assert core.state.resolved == {1: "skipped", 2: "skipped"}


def test_low_coverage_needs_a_second_accept(tmp_path, protocol):
    radio = FakeRadio(coverage={"rx-1": 0.98, "rx-2": 0.4})
    _root, core = new_core(tmp_path, protocol, radio=radio)
    later = _run_trial(core, T0 + SECOND)
    core.handle(Accept(), later)
    assert core.state.undecided_attempt is not None
    assert "rx-2 delivered 40%" in core.runtime.message
    core.handle(Accept(), later + SECOND)
    assert core.state.attempts[0].decision == "accepted"


def test_accept_waits_for_coverage(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.tick(T0 + 6 * SECOND)
    core.handle(ConfirmAction(), T0 + 7 * SECOND)
    core.tick(T0 + 12 * SECOND)
    assert core.check(Accept(), T0 + 12 * SECOND) == "still measuring receiver coverage"
    core.tick(T0 + 13 * SECOND)
    assert core.check(Accept(), T0 + 13 * SECOND) is None


def test_radio_interruption_invalidates_and_blocks_until_healthy(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.handle(RadioInterrupted("gateway unplugged"), T0 + 3 * SECOND)
    assert core.state.attempts[0].outcome == "invalid"
    core.handle(Retry(), T0 + 4 * SECOND)
    assert "radio" in core.check(StartTrial(), T0 + 5 * SECOND)
    core.handle(HealthReport("radio", InputHealth("ok", "live")), T0 + 6 * SECOND)
    assert core.check(StartTrial(), T0 + 7 * SECOND) is None


def test_repeated_press_is_ignored(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.tick(T0 + 6 * SECOND)
    core.handle(ConfirmAction(), T0 + 6 * SECOND + 100_000_000)
    assert core.state.active_attempt.action_confirmed_ns is None
    assert core.runtime.message == "ignored a repeated press"


def test_crash_during_attempt_resumes_into_review(tmp_path, protocol):
    root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.tick(T0 + 6 * SECOND)
    core.writer.close()  # the process dies with the attempt running
    writer, state = open_session(root)
    from fall_detection.recording.engine import EngineConfig, SessionCore

    resumed = SessionCore(writer, state, EngineConfig(), radio=FakeRadio())
    resumed.open(T0 + 100 * SECOND, resumed=True)
    attempt = resumed.state.attempts[0]
    assert attempt.outcome == "incomplete"
    assert attempt.ended_ns == T0 + 6 * SECOND
    assert resumed.state.undecided_attempt is attempt
    resumed.handle(HealthReport("radio", InputHealth("ok", "live")), T0 + 101 * SECOND)
    resumed.handle(Retry(), T0 + 102 * SECOND)
    resumed.handle(StartTrial(), T0 + 103 * SECOND)
    assert resumed.state.active_attempt.number == 2


def test_close_pauses_and_marks_running_attempt_incomplete(tmp_path, protocol):
    video = FakeVideo()
    root, core = new_core(tmp_path, protocol, video=video)
    core.handle(StartTrial(), T0 + SECOND)
    core.handle(Close(), T0 + 2 * SECOND)
    assert core.runtime.closed and core.writer.closed
    state = session_state(root)
    assert state.attempts[0].outcome == "incomplete"
    assert not state.open
    assert video.gates == [True, False]


def test_write_failure_becomes_a_fault(tmp_path, protocol, monkeypatch):
    _root, core = new_core(tmp_path, protocol)

    def broken(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", broken)
    core.handle(StartTrial(), T0 + SECOND)
    assert core.runtime.fault is not None
    assert core.state.active_attempt is None  # nothing applied that was not written
    assert core.check(StartTrial(), T0 + 2 * SECOND).startswith("the session cannot")
    monkeypatch.undo()
    core.handle(Close(), T0 + 3 * SECOND)
    assert core.runtime.closed


def test_plan_revision_keeps_locked_trials_and_applies_once(tmp_path, protocol):
    root, core = new_core(tmp_path, protocol)
    later = _run_trial(core, T0 + SECOND)
    core.handle(Accept(), later)
    state = core.state
    draft = Draft(
        state.plan,
        locked=state.locked_count,
        version=state.plan_version,
        next_trial=state.next_trial,
    )
    draft.move([2], 0)  # the second fall trial goes first
    draft.set_field([0], "activity_label", "non_fall")
    draft.duplicate([1])
    revision = draft.commit()
    core.handle(RevisePlan(revision, "participant asked"), later + SECOND)
    plan = core.state.plan
    assert plan[0].trial == 1
    assert plan[1].scenario.activity_label == "non_fall"
    assert plan[1].scenario.id.startswith("stand-fall__rev2")
    assert [t.trial for t in plan] == [1, 4, 2, 5, 3]  # the copy gets a new number
    # The same revision cannot be applied twice.
    core.handle(RevisePlan(revision, "again"), later + 2 * SECOND)
    assert core.state.plan_version == 2
    assert replay(read_log(root / "session.log.jsonl").events) == core.state


def test_completed_plan_can_be_extended(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    now = T0 + SECOND
    for _ in range(4):
        core.handle(Skip(), now)
        now += SECOND
    assert core.state.complete
    state = core.state
    draft = Draft(
        state.plan,
        locked=state.locked_count,
        version=state.plan_version,
        next_trial=state.next_trial,
    )
    draft.add_scenarios([state.plan[0].scenario], 1, after=None)
    core.handle(RevisePlan(draft.commit(), "one more"), now)
    assert not core.state.complete
    assert core.check(StartTrial(), now + SECOND) is None


def test_note_links_to_current_attempt(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.handle(StartTrial(), T0 + SECOND)
    core.handle(AddNote("stumbled at the start"), T0 + 2 * SECOND)
    note = core.state.notes[0]
    assert note["attempt_key"] == core.state.attempts[0].key
    assert note["trial"] == 1


def test_continuous_mode_runs_and_accepts_segments_on_its_own(tmp_path, protocol):
    from fall_detection.protocol.loader import protocol_from_mapping

    continuous = protocol_from_mapping(
        {
            "schema_version": 1,
            "protocol_id": "continuous",
            "title": "Continuous",
            "defaults": {
                "countdown_seconds": 0,
                "action_seconds": 60,
                "recovery_seconds": 0,
            },
            "blocks": [
                {
                    "id": "activity",
                    "title": "Activity",
                    "scenarios": [
                        {
                            "id": "activity",
                            "activity_label": "non_fall",
                            "title": "Everyday activity",
                            "instruction": "Go about your day.",
                            "repetitions": 3,
                        }
                    ],
                }
            ],
        }
    )
    video = FakeVideo()
    _root, core = new_core(
        tmp_path,
        continuous,
        mode="continuous",
        video=video,
        config=EngineConfig(confirmation_required=False, auto=True),
    )
    assert core.state.active_attempt is not None  # started on its own
    core.tick(T0 + 60 * SECOND)
    assert core.state.attempts[0].decision == "accepted"
    assert core.state.active_attempt.number == 1
    assert core.state.active_attempt.trial == 2
    core.tick(T0 + 62 * SECOND)
    assert core.state.attempts[0].quality is not None
    assert video.gates and False not in video.gates  # the gate stays open


def test_allowed_commands_match_check(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    for now in (T0, T0 + SECOND):
        allowed = core.allowed(now)
        for kind in (StartTrial, ConfirmAction, Abort, Accept, Retry, Skip):
            assert (kind in allowed) == (core.check(kind(), now) is None)


def test_closed_writer_refuses_appends(tmp_path, protocol):
    _root, core = new_core(tmp_path, protocol)
    core.writer.close()
    try:
        core.writer.append("note", {"text": "x", "trial": None, "attempt_key": None})
    except LogWriteError:
        pass
    else:  # pragma: no cover
        raise AssertionError("append after close must fail")
