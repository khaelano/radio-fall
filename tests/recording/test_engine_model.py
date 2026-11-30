"""Model-based test: random operator, input and crash sequences keep the invariants.

Hypothesis drives the engine with arbitrary interleavings of commands, time,
radio health, interruptions, plan edits, crashes (including torn writes) and
resumes. After every step the log must replay to the engine's state and the
session must satisfy the rules of the format.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from fall_detection.recording.engine import (
    USER_COMMANDS,
    Accept,
    AddNote,
    ConfirmAction,
    EngineConfig,
    HealthReport,
    InputHealth,
    RadioInterrupted,
    RevisePlan,
    SessionCore,
    StartTrial,
)
from fall_detection.recording.layout import open_session
from fall_detection.recording.log import read_log
from fall_detection.recording.plan import Draft
from fall_detection.recording.state import PHASES, replay

from .conftest import SECOND, FakeRadio, new_core, small_protocol

CONFIG = EngineConfig()


class CollectionMachine(RuleBasedStateMachine):
    def __init__(self) -> None:
        super().__init__()
        self.directory = Path(tempfile.mkdtemp())
        self.radio = FakeRadio()
        self.now = 1_000 * SECOND
        self.root, self.core = new_core(
            self.directory, small_protocol(repetitions=2), radio=self.radio
        )
        self.locked_prefix: tuple[int, ...] = ()

    def teardown(self) -> None:
        self.core.writer.close()
        shutil.rmtree(self.directory, ignore_errors=True)

    # -- rules --------------------------------------------------------------

    @rule(seconds=st.sampled_from([0.1, 0.5, 1.0, 2.0, 5.0, 8.0, 13.0]))
    def advance(self, seconds: float) -> None:
        self.now += int(seconds * SECOND)
        self.core.tick(self.now)

    @rule()
    def advance_to_next_deadline(self) -> None:
        wake = self.core.next_wakeup_ns()
        if wake is not None and wake > self.now:
            self.now = wake
        self.core.tick(self.now)

    @rule(confirm_at=st.sampled_from([0.5, 3.0, 9.0]))
    def timed_trial(self, confirm_at: float) -> None:
        """Start a trial and confirm the action, possibly too late."""
        self.now += SECOND // 2
        self.core.handle(StartTrial(), self.now)
        attempt = self.core.state.active_attempt
        if attempt is None:
            return
        self.now = attempt.started_ns + int(attempt.scenario.countdown_seconds * SECOND)
        self.core.tick(self.now)  # the action starts on time
        self.now += int(confirm_at * SECOND)
        self.core.tick(self.now)
        self.core.handle(ConfirmAction(), self.now)

    @rule()
    def finish_and_accept(self) -> None:
        """Let the attempt run out, wait for coverage and accept (twice if warned)."""
        for _ in range(6):
            self.advance_to_next_deadline()
        for _ in range(2):
            self.now += SECOND // 2
            self.core.handle(Accept(), self.now)

    @rule(kind=st.sampled_from(USER_COMMANDS))
    def command(self, kind) -> None:
        self.now += SECOND // 2  # past the press debounce
        self.core.handle(kind(), self.now)

    @rule(ok=st.booleans())
    def radio_health(self, ok: bool) -> None:
        health = InputHealth("ok" if ok else "error", "live" if ok else "silent")
        self.core.handle(HealthReport("radio", health), self.now)

    @rule()
    def radio_interrupted(self) -> None:
        self.core.handle(RadioInterrupted("test interruption"), self.now)

    @rule(coverage=st.sampled_from([0.2, 0.95]))
    def set_coverage(self, coverage: float) -> None:
        self.radio.coverage = {"rx-1": coverage, "rx-2": 0.99}

    @rule()
    def note(self) -> None:
        self.core.handle(AddNote("note"), self.now)

    @rule(
        operation=st.sampled_from(["move", "remove", "duplicate", "relabel", "add"]),
        row=st.integers(0, 6),
    )
    def revise(self, operation: str, row: int) -> None:
        state = self.core.state
        draft = Draft(
            state.plan,
            locked=state.locked_count,
            version=state.plan_version,
            next_trial=state.next_trial,
        )
        if draft.rows:
            row %= len(draft.rows)
            if operation == "move":
                draft.move([row], 0)
            elif operation == "remove":
                draft.remove([row])
            elif operation == "duplicate":
                draft.duplicate([row])
            elif operation == "relabel":
                draft.set_field([row], "activity_label", "relabelled")
        if operation == "add" or not draft.rows:
            draft.add_scenarios([state.plan[0].scenario], 1, after=None)
        self.locked_prefix = tuple(t.trial for t in state.plan[: state.locked_count])
        self.now += SECOND // 2
        self.core.handle(RevisePlan(draft.commit(), "model test"), self.now)

    @rule(torn=st.booleans())
    def crash_and_resume(self, torn: bool) -> None:
        self.core.writer.close()
        if torn:
            with (self.root / "session.log.jsonl").open("ab") as stream:
                stream.write(b'{"seq": 1000, "type": "pha')
        writer, state = open_session(self.root)
        self.core = SessionCore(writer, state, CONFIG, radio=self.radio)
        self.now += 10 * SECOND
        self.core.open(self.now, resumed=True)
        self.core.handle(HealthReport("radio", InputHealth("ok", "live")), self.now)

    # -- invariants ---------------------------------------------------------

    @invariant()
    def log_replays_to_engine_state(self) -> None:
        if self.core.runtime.fault is None:
            events = read_log(self.root / "session.log.jsonl").events
            assert replay(events) == self.core.state

    @invariant()
    def at_most_one_active_attempt(self) -> None:
        active = [a for a in self.core.state.attempts if a.active]
        assert len(active) <= 1
        assert all(not a.active for a in self.core.state.attempts[:-1])

    @invariant()
    def resolved_trials_lead_the_plan(self) -> None:
        state = self.core.state
        flags = [trial.trial in state.resolved for trial in state.plan]
        assert flags == sorted(flags, reverse=True)
        numbers = [trial.trial for trial in state.plan]
        assert len(numbers) == len(set(numbers))
        assert numbers[: len(self.locked_prefix)] == list(self.locked_prefix)

    @invariant()
    def attempts_are_well_formed(self) -> None:
        for attempt in self.core.state.attempts:
            times = [attempt.started_ns] + [at for _phase, at in attempt.phases]
            assert times == sorted(times)
            names = [name for name, _at in attempt.phases]
            assert [PHASES.index(n) for n in names] == sorted(
                {PHASES.index(n) for n in names}
            )
            if attempt.ended_ns is not None:
                assert attempt.ended_ns >= times[-1]
            if attempt.decision == "accepted":
                assert attempt.outcome == "completed"
                assert attempt.action_confirmed_ns is not None
                assert attempt.quality is not None
            if attempt.decision is not None:
                assert attempt.ended_ns is not None

    @invariant()
    def allowed_matches_check(self) -> None:
        allowed = self.core.allowed(self.now)
        for kind in USER_COMMANDS:
            assert (kind in allowed) == (self.core.check(kind(), self.now) is None)


CollectionMachine.TestCase.settings = settings(
    max_examples=150,
    stateful_step_count=40,
    derandomize=True,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
TestCollectionMachine = CollectionMachine.TestCase
