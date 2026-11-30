"""Blocking review work: journal reads, plot summaries, and indexed video."""

from __future__ import annotations

import csv
import hashlib
import io
from pathlib import Path
from threading import Event

import numpy as np

from fall_detection import _radio_native as native
from fall_detection.analysis.session_frames import load_analysis_session
from fall_detection.recording.layout import DataPaths
from fall_detection.recording.reader import RecordedSession, open_recorded
from fall_detection.recording.review import ReviewStore

from ..widgets import Cancelled


def load_session(source: Path, paths: DataPaths, progress, cancelled: Event) -> tuple:
    """Open one analysis view and its external review without blocking Qt."""
    recorded = open_recorded(source)
    if cancelled.is_set():
        raise Cancelled
    store = ReviewStore.for_session(paths, recorded.session_id)
    analysis = load_analysis_session(
        source,
        paths.frames(recorded.session_id),
        annotations_dir=paths.annotations,
        progress=progress,
    )
    if cancelled.is_set():
        raise Cancelled
    return recorded, analysis, store, store.load()


def plot_attempt(session, key: str, cancelled: Event) -> dict:
    """Summarize CSI per receiver for linked review plots.

    Motion is the absolute change in mean log magnitude, for visual inspection.
    Coverage is packet presence in 100 ms bins, not a collection acceptance test.
    The heatmap uses raw reported slot order, capped at 1600 time samples.
    """
    raw = session.attempt_frames(
        key, columns=["receiver_id", "capture_time_ns", "csi", "rssi"]
    )
    if cancelled.is_set():
        raise Cancelled
    records = raw.to_pydict()
    start, end = session.windows[key]
    end = end or start
    receivers = sorted(set(records["receiver_id"]))
    result = {"start_ns": start, "end_ns": end, "receivers": {}}
    for receiver in receivers:
        indices = sorted(
            (
                i
                for i, r in enumerate(records["receiver_id"])
                if r == receiver and records["capture_time_ns"][i] is not None
            ),
            key=lambda i: records["capture_time_ns"][i],
        )
        if not indices:
            continue
        times = np.array(
            [(records["capture_time_ns"][i] - start) / 1e9 for i in indices]
        )
        width = max(len(records["csi"][i]) // 2 for i in indices)
        amplitudes = np.full((len(indices), width), np.nan, dtype=np.float32)
        for at, i in enumerate(indices):
            if at % 1000 == 0 and cancelled.is_set():
                raise Cancelled
            iq = np.frombuffer(records["csi"][i], dtype=np.int8).astype(np.float32)
            pairs = len(iq) // 2
            amplitudes[at, :pairs] = np.hypot(
                iq[: 2 * pairs : 2], iq[1 : 2 * pairs : 2]
            )
        magnitude = np.nanmean(np.log1p(amplitudes), axis=1)
        motion = np.abs(np.diff(magnitude, prepend=magnitude[0]))
        stride = max(1, len(times) // 1600)
        edges = np.arange(0, max(0.1, (end - start) / 1e9) + 0.1, 0.1)
        present = (np.histogram(times, edges)[0] > 0).astype(float)
        result["receivers"][receiver] = {
            "time": times[::stride],
            "motion": motion[::stride],
            "amplitude": amplitudes[::stride].T,
            "rssi": np.array([records["rssi"][i] for i in indices])[::stride],
            "coverage_time": edges[:-1],
            "coverage": present,
        }
    return result


def session_coverage(session, cancelled: Event) -> dict:
    """One-second packet presence for each receiver across the whole session."""
    raw = session.frames.frames(columns=["receiver_id", "capture_time_ns"])
    import pyarrow as pa

    data = pa.table(raw).to_pydict()
    if cancelled.is_set():
        raise Cancelled
    rows = [
        (r, t)
        for r, t in zip(data["receiver_id"], data["capture_time_ns"], strict=True)
        if t is not None
    ]
    if not rows:
        return {"origin_ns": 0, "receivers": {}}
    origin = min(t for _, t in rows)
    end = max(t for _, t in rows)
    edges = np.arange(0, max(1, (end - origin) / 1e9) + 1, 1)
    return {
        "origin_ns": origin,
        "receivers": {
            r: (
                edges[:-1],
                (
                    np.histogram(
                        [(t - origin) / 1e9 for name, t in rows if name == r], edges
                    )[0]
                    > 0
                ).astype(float),
            )
            for r in sorted({r for r, _ in rows})
        },
    }


def video_frame(
    recorded: RecordedSession, at_ns: int, paths: DataPaths, cancelled: Event
) -> tuple | None:
    """Decode the nearest indexed video frame at a host observation time.

    Only the selected segment is extracted. Its cache key includes the source
    identity, so an archive and matching folder share media without collisions.
    """
    segment = next(
        (
            s
            for s in recorded.segments
            if s.first_ns is not None
            and s.first_ns <= at_ns <= (s.last_ns or s.first_ns)
        ),
        None,
    )
    if segment is None:
        return None
    rows = list(
        csv.DictReader(io.StringIO(recorded.read(segment.frames_file).decode()))
    )
    if cancelled.is_set():
        raise Cancelled
    if not rows:
        return None
    row = min(
        rows, key=lambda r: abs(int(r["host_read_completed_monotonic_ns"]) - at_ns)
    )
    identity = native.storage_source_fingerprint(str(recorded.source))
    key = hashlib.sha256((identity + segment.file).encode()).hexdigest()
    media = (
        paths.interim
        / "review-media"
        / recorded.session_id
        / (key + Path(segment.file).suffix)
    )
    if recorded.source.is_dir():
        media = recorded.source / segment.file
    elif not media.is_file():
        media.parent.mkdir(parents=True, exist_ok=True)
        native.storage_extract_member(str(recorded.source), segment.file, str(media))
    if cancelled.is_set():
        raise Cancelled
    from fractions import Fraction

    import av

    with av.open(str(media)) as container:
        stream = container.streams.video[0]
        target = Fraction(int(row["presentation_pts"])) * Fraction(
            int(row["time_base_num"]), int(row["time_base_den"])
        )
        container.seek(
            max(0, int(target / stream.time_base)), stream=stream, backward=True
        )
        best = None
        for frame in container.decode(stream):
            if cancelled.is_set():
                raise Cancelled
            best = frame
            if frame.pts is not None and frame.pts * frame.time_base >= target:
                break
        if best is None:
            return None
        rgb = best.to_ndarray(format="rgb24")
        return (
            rgb.shape[1],
            rgb.shape[0],
            rgb.tobytes(),
            int(row["host_read_completed_monotonic_ns"]),
        )
