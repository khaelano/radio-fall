"""Crash safety of the session log."""

from __future__ import annotations

import pytest

from fall_detection.recording.engine import Accept, ConfirmAction, StartTrial
from fall_detection.recording.layout import open_session, session_state
from fall_detection.recording.log import (
    LogError,
    LogLockedError,
    LogWriter,
    is_locked,
    parse_log,
    read_log,
)
from fall_detection.recording.state import replay

from .conftest import SECOND, new_core


def _recorded(tmp_path, protocol):
    root, core = new_core(tmp_path, protocol)
    t = 1_001 * SECOND
    core.handle(StartTrial(), t)
    core.tick(t + 5 * SECOND)
    core.handle(ConfirmAction(), t + 6 * SECOND)
    core.tick(t + 11 * SECOND)
    core.tick(t + 13 * SECOND)
    core.handle(Accept(), t + 14 * SECOND)
    core.handle(StartTrial(), t + 15 * SECOND)
    core.writer.close()
    return root


def test_parse_log_every_truncation_keeps_a_valid_prefix(tmp_path, protocol):
    root = _recorded(tmp_path, protocol)
    data = (root / "session.log.jsonl").read_bytes()
    full = parse_log(data)
    boundaries = {0}
    position = 0
    for event in full.events:
        position += len(event.to_line())
        boundaries.add(position)
    for cut in range(len(data) + 1):
        contents = parse_log(data[:cut])
        expected = max(b for b in boundaries if b <= cut)
        assert contents.valid_bytes == expected
        assert contents.torn == data[expected:cut]
        replay(contents.events)  # every prefix is a consistent session


def test_reopen_repairs_a_torn_tail_and_keeps_a_backup(tmp_path, protocol):
    root = _recorded(tmp_path, protocol)
    log = root / "session.log.jsonl"
    events = read_log(log).events
    with log.open("ab") as stream:
        stream.write(b'{"seq": 99, "t_ns": 1, "ut')
    writer, state = open_session(root)
    try:
        assert len(writer.events) == len(events)
        assert state == replay(events)
        backups = list(root.glob("session.log.jsonl.torn-*"))
        assert [b.read_bytes() for b in backups] == [b'{"seq": 99, "t_ns": 1, "ut']
        writer.append(
            "note", {"text": "after repair", "trial": None, "attempt_key": None}
        )
    finally:
        writer.close()
    assert session_state(root).notes[-1]["text"] == "after repair"


def test_nul_padding_after_power_loss_is_a_torn_tail(tmp_path, protocol):
    root = _recorded(tmp_path, protocol)
    data = (root / "session.log.jsonl").read_bytes()
    contents = parse_log(data + b"\x00" * 64)
    assert contents.valid_bytes == len(data)


def test_corruption_before_the_last_line_is_an_error(tmp_path, protocol):
    root = _recorded(tmp_path, protocol)
    lines = (root / "session.log.jsonl").read_bytes().splitlines(keepends=True)
    lines[2] = b"garbage\n"
    with pytest.raises(LogError):
        parse_log(b"".join(lines))
    del lines[2]
    with pytest.raises(LogError, match="seq"):
        parse_log(b"".join(lines[:2] + lines[3:]))


def test_second_writer_is_refused_and_lock_is_visible(tmp_path, protocol):
    root, core = new_core(tmp_path, protocol)
    log = root / "session.log.jsonl"
    assert is_locked(log)
    with pytest.raises(LogLockedError):
        LogWriter.open(log)
    core.writer.close()
    assert not is_locked(log)
