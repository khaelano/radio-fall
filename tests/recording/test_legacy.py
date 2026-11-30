"""Converting schema-2 sessions to format 3."""

from __future__ import annotations

import json

import pytest

from fall_detection.recording.legacy import (
    LegacyError,
    convert_legacy,
    convert_to_archive,
)
from fall_detection.recording.reader import open_recorded

from .conftest import ENVIRONMENT, small_protocol


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value) if not isinstance(value, str) else value)


def _attempt(root, ordinal, scenario, number, status, start, end, **extra):
    key = f"trials/{ordinal:03d}_{scenario}/attempt_{number:02d}"
    _write(
        root / key / "attempt.json",
        {
            "artifact_schema_version": 2,
            "trial_ordinal": ordinal,
            "repetition": 1,
            "scenario_id": scenario,
            "activity_label": "walk_to_stand"
            if scenario == "walk-stand"
            else "stand_to_fall",
            "status": status,
            "started_monotonic_ns": start,
            "ended_monotonic_ns": end,
            **extra,
        },
    )
    return key


@pytest.fixture
def legacy_session(tmp_path):
    """Trial 1: invalid then accepted; trial 2: rejected then skipped from review;
    trial 3: skipped without an attempt; trial 4 never reached."""
    root = tmp_path / "20261101T000000000000Z"
    protocol = small_protocol()
    _write(root / "protocol.json", protocol.source)
    _write(
        root / "session.json",
        {
            "artifact_schema_version": 2,
            "session_id": root.name,
            "participant_id": "p01",
            "operator": "op",
            "location": "",
            "notes": "",
            "protocol_id": protocol.protocol_id,
            "protocol_hash": protocol.source_hash,
            "started_at_utc": "2026-11-01T00:00:00+00:00",
            "status": "ended",
            "ended_monotonic_ns": 900,
            "environment": ENVIRONMENT,
        },
    )
    _attempt(root, 1, "walk-stand", 1, "invalid", 100, 110, invalid_reason="radio lost")
    _attempt(root, 1, "walk-stand", 2, "accepted", 200, 218)
    _attempt(root, 2, "walk-stand", 1, "rejected", 300, 318)
    _attempt(root, 2, "walk-stand", 2, "skipped", 400, 418)
    events = [
        {"kind": "session_started", "monotonic_ns": 50},
        {
            "kind": "attempt_started",
            "trial_ordinal": 1,
            "attempt": 1,
            "monotonic_ns": 100,
        },
        {
            "kind": "phase_changed",
            "state": "countdown",
            "trial_ordinal": 1,
            "attempt": 1,
            "monotonic_ns": 100,
        },
        {"kind": "radio_interrupted", "reason": "radio lost", "monotonic_ns": 110},
        {
            "kind": "attempt_started",
            "trial_ordinal": 1,
            "attempt": 2,
            "monotonic_ns": 200,
        },
        {
            "kind": "phase_changed",
            "state": "countdown",
            "trial_ordinal": 1,
            "attempt": 2,
            "monotonic_ns": 200,
        },
        {
            "kind": "phase_changed",
            "state": "action",
            "trial_ordinal": 1,
            "attempt": 2,
            "monotonic_ns": 205,
        },
        {
            "kind": "action_confirmed",
            "trial_ordinal": 1,
            "attempt": 2,
            "monotonic_ns": 208,
        },
        {
            "kind": "phase_changed",
            "state": "recovery",
            "trial_ordinal": 1,
            "attempt": 2,
            "monotonic_ns": 208,
        },
        {
            "kind": "trial_resolved",
            "trial_ordinal": 1,
            "attempt": 2,
            "disposition": "accepted",
            "monotonic_ns": 220,
        },
        {
            "kind": "attempt_started",
            "trial_ordinal": 2,
            "attempt": 1,
            "monotonic_ns": 300,
        },
        {
            "kind": "phase_changed",
            "state": "countdown",
            "trial_ordinal": 2,
            "attempt": 1,
            "monotonic_ns": 300,
        },
        {
            "kind": "attempt_started",
            "trial_ordinal": 2,
            "attempt": 2,
            "monotonic_ns": 400,
        },
        {
            "kind": "phase_changed",
            "state": "countdown",
            "trial_ordinal": 2,
            "attempt": 2,
            "monotonic_ns": 400,
        },
        {
            "kind": "trial_resolved",
            "trial_ordinal": 2,
            "attempt": 2,
            "disposition": "skipped",
            "monotonic_ns": 420,
        },
        {
            "kind": "trial_resolved",
            "trial_ordinal": 3,
            "attempt": 0,
            "disposition": "skipped",
            "monotonic_ns": 430,
        },
    ]
    _write(root / "events.jsonl", "".join(json.dumps(e) + "\n" for e in events))
    return root


def test_statuses_decisions_and_keys_are_preserved(legacy_session):
    converted = convert_legacy(legacy_session)
    state = converted.state
    assert [(a.key, a.status) for a in state.attempts] == [
        ("trials/001_walk-stand/attempt_01", "invalid"),
        ("trials/001_walk-stand/attempt_02", "accepted"),
        ("trials/002_walk-stand/attempt_01", "rejected"),
        ("trials/002_walk-stand/attempt_02", "skipped"),
    ]
    assert state.attempts[0].reason == "radio lost"
    assert state.attempts[1].phases == (
        ("countdown", 200),
        ("action", 205),
        ("recovery", 208),
    )
    assert (state.attempts[1].started_ns, state.attempts[1].ended_ns) == (200, 218)
    assert state.attempts[1].action_confirmed_ns == 208
    assert dict(state.resolved) == {1: "accepted", 2: "skipped", 3: "skipped"}
    assert state.current_trial.trial == 4
    assert not state.open
    assert "session.json" in converted.drop and "events.jsonl" in converted.drop


def test_archive_conversion_reads_back(legacy_session, tmp_path):
    target = tmp_path / "out" / f"{legacy_session.name}.zip"
    converted = convert_to_archive(legacy_session, target)
    recorded = open_recorded(target)
    assert recorded.state == converted.state
    assert recorded.created["legacy"]["status"] == "ended"
    with pytest.raises(LegacyError, match="already format 3"):
        convert_legacy(target)
