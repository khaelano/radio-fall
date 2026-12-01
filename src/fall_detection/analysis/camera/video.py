"""Decoded camera frames of a recorded session, selected by host time.

Each camera segment has a frame index (``*.frames.csv``) whose rows follow the
decode order of the segment's video. A frame's time is the host monotonic time
at which the capture process finished reading it
(``host_read_completed_monotonic_ns``), the clock of the CSI windows. Exposure
time and USB delay before that read are unknown.
"""

from __future__ import annotations

import io
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import polars as pl

# Frame-index and decoded presentation times may differ by container rounding
# (Matroska stores milliseconds); anything larger means the rows do not match.
PTS_TOLERANCE_S = 0.002


class _Segment(Protocol):
    index: int
    file: str
    frames_file: str

    def overlaps(self, start_ns: int, end_ns: int) -> bool: ...


class _Session(Protocol):
    segments: Sequence[_Segment]

    def read(self, relative: str) -> bytes: ...


@dataclass(frozen=True)
class Frame:
    """One decoded frame inside a requested interval.

    Attributes:
        interval: Position of the interval in the request.
        segment: Camera segment number.
        frame: Frame number within the segment, from 0 in decode order.
        host_ns: Host monotonic time at which the frame read completed.
        image: Pixels as a ``height x width x 3`` uint8 array.
    """

    interval: int
    segment: int
    frame: int
    host_ns: int
    image: np.ndarray


def segment_frame_times(session: _Session, segment: _Segment) -> pl.DataFrame:
    """Read a segment's frame index.

    Args:
        session: Recorded session with ``read`` (see ``recording.reader``).
        segment: One of the session's camera segments.

    Returns:
        One row per frame in decode order with ``frame``, ``pts_s`` and
        ``host_ns``.

    Raises:
        ValueError: If frame numbers are not 0, 1, 2, ... or host times decrease.
    """
    table = pl.read_csv(io.BytesIO(session.read(segment.frames_file)))
    frames = table.select(
        pl.col("frame_index").cast(pl.Int64).alias("frame"),
        (
            pl.col("presentation_pts")
            * pl.col("time_base_num")
            / pl.col("time_base_den")
        ).alias("pts_s"),
        pl.col("host_read_completed_monotonic_ns").cast(pl.Int64).alias("host_ns"),
    )
    if not np.array_equal(frames["frame"].to_numpy(), np.arange(len(frames))):
        raise ValueError(f"{segment.frames_file}: frame numbers are not consecutive")
    if np.any(np.diff(frames["host_ns"].to_numpy()) < 0):
        raise ValueError(f"{segment.frames_file}: host times decrease")
    return frames


def _interval_of(
    times: np.ndarray, starts: np.ndarray, ends: np.ndarray, order: np.ndarray
) -> np.ndarray:
    """Return each time's interval position in the request, or -1."""
    sorted_starts = starts[order]
    slot = np.searchsorted(sorted_starts, times, side="right") - 1
    inside = slot >= 0
    candidate = order[np.clip(slot, 0, None)]
    inside &= times < ends[candidate]
    return np.where(inside, candidate, -1)


def iter_interval_frames(
    session: _Session,
    intervals: Sequence[tuple[int, int]],
    *,
    pixel_format: str = "bgr24",
) -> Iterator[Frame]:
    """Decode every frame whose host time lies in one of the intervals.

    Segments without frames in any interval are not opened. Within a segment,
    frames are yielded in decode order; segments follow the session's order.

    Args:
        session: Recorded session with ``segments`` and ``read``.
        intervals: Non-overlapping ``[start_ns, end_ns)`` host-time intervals.
        pixel_format: PyAV pixel format of the returned images.

    Yields:
        Frames inside the intervals, tagged with the interval position.

    Raises:
        ValueError: If intervals overlap, or a segment's decoded frames do not
            match its frame index in count or presentation time.
    """
    import av

    if not intervals:
        return
    starts = np.array([start for start, _ in intervals], dtype=np.int64)
    ends = np.array([end for _, end in intervals], dtype=np.int64)
    order = np.argsort(starts, kind="stable")
    if np.any(ends < starts) or np.any(starts[order][1:] < ends[order][:-1]):
        raise ValueError("Intervals must be ordered pairs that do not overlap")
    for segment in session.segments:
        if not any(segment.overlaps(int(s), int(e)) for s, e in zip(starts, ends)):
            continue
        times = segment_frame_times(session, segment)
        host = times["host_ns"].to_numpy()
        pts = times["pts_s"].to_numpy()
        owner = _interval_of(host, starts, ends, order)
        if not np.any(owner >= 0):
            continue
        last_wanted = int(np.flatnonzero(owner >= 0)[-1])
        decoded = 0
        with av.open(io.BytesIO(session.read(segment.file))) as container:
            stream = container.streams.video[0]
            for picture in container.decode(stream):
                if decoded >= len(host):
                    raise ValueError(f"{segment.file}: more frames than its index")
                if abs(float(picture.pts * stream.time_base) - pts[decoded]) > (
                    PTS_TOLERANCE_S
                ):
                    raise ValueError(
                        f"{segment.file}: frame {decoded} differs from its index"
                    )
                if owner[decoded] >= 0:
                    yield Frame(
                        interval=int(owner[decoded]),
                        segment=segment.index,
                        frame=decoded,
                        host_ns=int(host[decoded]),
                        image=picture.to_ndarray(format=pixel_format),
                    )
                decoded += 1
                if decoded > last_wanted:
                    break
        if decoded <= last_wanted:
            raise ValueError(f"{segment.file}: fewer frames than its index")
