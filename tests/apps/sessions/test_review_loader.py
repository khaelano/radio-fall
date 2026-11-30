"""Review summaries stay correct and cheap on large sessions."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import numpy as np
import pyarrow as pa

from fall_detection.apps.sessions.review.loader import _peaks, session_coverage

SECOND = 1_000_000_000


class _Frames:
    def __init__(self, table):
        self.table = table

    def frames(self, columns):
        return self.table.select(columns)


def test_session_coverage_marks_seconds_with_frames_per_receiver():
    origin = 50 * SECOND
    table = pa.table(
        {
            "receiver_id": ["rx-2", "rx-1", "rx-1", "rx-2", "rx-1"],
            "capture_time_ns": [
                origin,
                origin + SECOND // 2,
                origin + 3 * SECOND + 1,
                None,
                origin + 3 * SECOND + 5,
            ],
        }
    )
    session = SimpleNamespace(frames=_Frames(table))
    result = session_coverage(session, threading.Event())
    assert result["origin_ns"] == origin
    assert list(result["receivers"]) == ["rx-1", "rx-2"]
    seconds, present = result["receivers"]["rx-1"]
    assert seconds.tolist() == [0, 1, 2, 3]
    assert present.tolist() == [1, 0, 0, 1]
    assert result["receivers"]["rx-2"][1].tolist() == [1, 0, 0, 0]


def test_session_coverage_without_capture_times_is_empty():
    table = pa.table(
        {"receiver_id": ["rx-1"], "capture_time_ns": pa.array([None], pa.int64())}
    )
    result = session_coverage(SimpleNamespace(frames=_Frames(table)), threading.Event())
    assert result == {"origin_ns": 0, "receivers": {}}


def test_peaks_keep_a_short_burst_that_striding_would_drop():
    values = np.zeros(100)
    values[45] = 9.0  # one sample of a fall burst, between stride points
    assert values[::22].max() == 0.0
    pooled = _peaks(values, 22)
    assert pooled.max() == 9.0
    assert len(pooled) == len(values[::22])
    assert _peaks(values, 1) is values
