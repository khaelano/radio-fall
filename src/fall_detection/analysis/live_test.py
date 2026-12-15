"""Trial-level evaluation of the live test: decisions, latency and radio delivery.

The live test runs cued trials (``configs/collection/live_test.json``) while
the CSI detector (``csi-live``) and the camera detector
(``python -m fall_detection.apps.camera``) write ``predictions.jsonl``. The
cue tool (``tools/thesis/cue_trials.py``) writes the same ``trials.jsonl``
into both run directories. Every time is on the host: ``*_ns`` fields without
``wall`` are ``CLOCK_MONOTONIC`` (the clock of the CSI detector), and marker
rows also carry ``wall_ns`` (``CLOCK_REALTIME``) so the two can be related.

A window belongs to a trial when its centre lies in the trial's action
interval (``rule="centre"``, as offline windows are labelled by their centre)
or, with ``rule="overlap"``, when it overlaps the interval. A trial is a fall
when any of its scored windows reaches the threshold. Unknown windows (the
detector's coverage gate or other failures) are ignored by default; with
``unknown="non_fall"`` they count as a score of zero. A trial without a usable
window is invalid for that system.

Delivery per receiver comes from the gateway journals: ``N_received`` is the
number of unique transmitter sequence numbers a receiver delivered, ``N_sent``
the span of the transmitter's counter, ``f = N_received / t`` and
``r = (N_sent - N_received) / N_sent``, which counts radio loss, scheduled
absence and transport loss together.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

from .attempt_metrics import THRESHOLD, confusion_counts, rates

SAMPLE_RATE_HZ = 120
UNKNOWN_POLICIES = ("ignore", "non_fall")
WINDOW_RULES = ("centre", "overlap")
MARKERS = "trials.jsonl"
PREDICTIONS = "predictions.jsonl"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Complete JSON rows of a log; a partial last line is left out."""
    rows = []
    with path.open("rb") as stream:
        for line in stream:
            if line.endswith(b"\n") and line.strip():
                rows.append(json.loads(line))
    return rows


def read_trials(path: Path) -> pl.DataFrame:
    """Trial attempts from the cue tool's markers.

    Args:
        path: ``trials.jsonl``.

    Returns:
        One row per started attempt: ``trial``, ``attempt``, ``scenario_id``,
        ``activity_label``, ``target`` (1 for a fall), ``start_ns``,
        ``end_ns``, ``start_wall_ns``, ``end_wall_ns``, ``status``
        (``accepted``, ``invalid`` or ``open``) and ``reason``.

    Raises:
        ValueError: A marker refers to an attempt that was never started.
    """
    attempts: dict[tuple[int, int], dict[str, Any]] = {}
    for row in read_jsonl(path):
        event = row.get("event")
        if event not in (
            "trial_started",
            "trial_ended",
            "trial_accepted",
            "trial_invalid",
        ):
            continue
        key = (int(row["trial"]), int(row["attempt"]))
        if event == "trial_started":
            attempts[key] = {
                "trial": key[0],
                "attempt": key[1],
                "scenario_id": row["scenario_id"],
                "activity_label": row["activity_label"],
                "target": int(row["expected"] == "fall"),
                "start_ns": int(row["host_monotonic_ns"]),
                "end_ns": None,
                "start_wall_ns": int(row["wall_ns"]),
                "end_wall_ns": None,
                "status": "open",
                "reason": "",
            }
            continue
        if key not in attempts:
            raise ValueError(f"{event} for trial {key} before it started")
        entry = attempts[key]
        if event == "trial_ended":
            entry["end_ns"] = int(row["host_monotonic_ns"])
            entry["end_wall_ns"] = int(row["wall_ns"])
        elif event == "trial_accepted":
            entry["status"] = "accepted"
        else:
            entry["status"] = "invalid"
            entry["reason"] = str(row.get("reason", ""))
    schema = {
        "trial": pl.Int64,
        "attempt": pl.Int64,
        "scenario_id": pl.String,
        "activity_label": pl.String,
        "target": pl.Int64,
        "start_ns": pl.Int64,
        "end_ns": pl.Int64,
        "start_wall_ns": pl.Int64,
        "end_wall_ns": pl.Int64,
        "status": pl.String,
        "reason": pl.String,
    }
    return pl.DataFrame(list(attempts.values()), schema=schema).sort("trial", "attempt")


def clock_offset_ns(path: Path) -> int:
    """Median ``wall_ns - host_monotonic_ns`` over a marker log's rows.

    Add it to a monotonic time to obtain the host wall-clock time.
    """
    offsets = [
        int(row["wall_ns"]) - int(row["host_monotonic_ns"])
        for row in read_jsonl(path)
        if "wall_ns" in row and "host_monotonic_ns" in row
    ]
    if not offsets:
        raise ValueError(f"No clock pairs in {path}")
    return int(np.median(offsets))


def read_predictions(path: Path, model_id: str | None = None) -> pl.DataFrame:
    """Window rows of a ``predictions.jsonl`` (CSI or camera detector).

    Args:
        path: The log.
        model_id: Keep only this model; required when the log holds several.

    Returns:
        ``model_id``, ``start_ns``, ``center_ns``, ``end_ns``,
        ``published_ns``, ``state`` and ``score`` (null when unknown).

    Raises:
        ValueError: The log holds several models and none was chosen.
    """
    rows = [
        {
            "model_id": row["model_id"],
            "start_ns": int(row["start_ns"]),
            "center_ns": int(row["center_ns"]),
            "end_ns": int(row["end_ns"]),
            "published_ns": int(row["published_ns"]),
            "state": row["state"],
            "score": None if row.get("score") is None else float(row["score"]),
        }
        for row in read_jsonl(path)
    ]
    frame = pl.DataFrame(
        rows,
        schema={
            "model_id": pl.String,
            "start_ns": pl.Int64,
            "center_ns": pl.Int64,
            "end_ns": pl.Int64,
            "published_ns": pl.Int64,
            "state": pl.String,
            "score": pl.Float64,
        },
    )
    models = frame["model_id"].unique().to_list()
    if model_id is None:
        if len(models) > 1:
            raise ValueError(f"{path} holds several models {models}; choose one")
        return frame
    return frame.filter(pl.col("model_id") == model_id)


def assign_windows(
    predictions: pl.DataFrame, trials: pl.DataFrame, *, rule: str = "centre"
) -> pl.DataFrame:
    """Attach each window to the trial attempt it belongs to.

    Args:
        predictions: Output of :func:`read_predictions`.
        trials: Output of :func:`read_trials` (attempts with an end).
        rule: ``centre`` (window centre in ``[start, end)``) or ``overlap``.

    Returns:
        One row per window and attempt it belongs to, with ``trial`` and
        ``attempt``; windows of no attempt are left out.
    """
    if rule not in WINDOW_RULES:
        raise ValueError(f"rule must be one of {WINDOW_RULES}")
    ended = trials.filter(pl.col("end_ns").is_not_null()).select(
        "trial", "attempt", pl.col("start_ns").alias("trial_start_ns"), "end_ns"
    )
    joined = predictions.join(ended.rename({"end_ns": "trial_end_ns"}), how="cross")
    if rule == "centre":
        inside = (pl.col("center_ns") >= pl.col("trial_start_ns")) & (
            pl.col("center_ns") < pl.col("trial_end_ns")
        )
    else:
        inside = (pl.col("start_ns") < pl.col("trial_end_ns")) & (
            pl.col("end_ns") > pl.col("trial_start_ns")
        )
    return joined.filter(inside).drop("trial_start_ns", "trial_end_ns")


def decide_trials(
    windows: pl.DataFrame,
    trials: pl.DataFrame,
    *,
    unknown: str = "ignore",
    threshold: float = THRESHOLD,
) -> pl.DataFrame:
    """Decide every trial attempt from its windows.

    Args:
        windows: Output of :func:`assign_windows`.
        trials: Output of :func:`read_trials`.
        unknown: ``ignore`` drops unknown windows; ``non_fall`` scores them 0.
        threshold: Window score at or above which the trial is a fall.

    Returns:
        ``trials`` with ``windows``, ``unknown_windows``, ``usable_windows``,
        ``score`` (highest usable score), ``predicted`` (null when the
        attempt has no usable window), ``valid`` and ``detection_ns`` (the
        ``published_ns`` of the first window at or above the threshold).
    """
    if unknown not in UNKNOWN_POLICIES:
        raise ValueError(f"unknown must be one of {UNKNOWN_POLICIES}")
    scored = windows.with_columns(
        (pl.col("state") == "score").alias("scored"),
        pl.when(pl.col("state") == "score")
        .then(pl.col("score"))
        .when(pl.lit(unknown == "non_fall"))
        .then(pl.lit(0.0))
        .otherwise(None)
        .alias("usable_score"),
    )
    summary = scored.group_by("trial", "attempt").agg(
        pl.len().alias("windows"),
        (~pl.col("scored")).sum().alias("unknown_windows"),
        pl.col("usable_score").is_not_null().sum().alias("usable_windows"),
        pl.col("usable_score").max().alias("score"),
        pl.col("published_ns")
        .filter(pl.col("usable_score") >= threshold)
        .min()
        .alias("detection_ns"),
    )
    result = trials.join(summary, on=["trial", "attempt"], how="left").with_columns(
        pl.col("windows").fill_null(0),
        pl.col("unknown_windows").fill_null(0),
        pl.col("usable_windows").fill_null(0),
    )
    return result.with_columns(
        (pl.col("usable_windows") > 0).alias("valid"),
        pl.when(pl.col("usable_windows") > 0)
        .then((pl.col("score") >= threshold).cast(pl.Int64))
        .otherwise(None)
        .alias("predicted"),
    )


def final_attempts(decided: pl.DataFrame) -> pl.DataFrame:
    """The accepted attempt of each trial (the last one when several)."""
    return (
        decided.filter(pl.col("status") == "accepted")
        .sort("trial", "attempt")
        .group_by("trial", maintain_order=True)
        .last()
    )


def trial_metrics(decided: pl.DataFrame) -> dict[str, Any]:
    """Counts and rates over valid trials, as for offline attempts.

    Args:
        decided: Final attempts with ``target``, ``predicted`` and ``valid``.

    Returns:
        ``trials``, ``invalid`` (no usable window), the four counts, the five
        rates (NaN for a zero denominator) and ``undefined``.
    """
    valid = decided.filter(pl.col("valid"))
    counts = confusion_counts(valid)
    values = rates(counts)
    return {
        "trials": decided.height,
        "invalid": decided.height - valid.height,
        **counts,
        **values,
        "undefined": ",".join(k for k, v in values.items() if math.isnan(v)),
    }


def read_onsets(
    path: Path, frames: pl.DataFrame | None, offset_ns: int
) -> pl.DataFrame:
    """Fall onsets (T_awal) annotated from the camera recording.

    The CSV has ``trial`` and ``attempt`` and exactly one of
    ``onset_frame`` (index in ``video_frames.csv``, drawn into each frame),
    ``onset_video_seconds`` (position in the recording, converted with the
    recorded frame rate; only for a recording in one file) or
    ``onset_wall_ns`` per row; ``annotator`` and ``note`` are optional.

    Args:
        path: Annotation CSV.
        frames: The camera run's ``video_frames.csv`` (``frame``,
            ``host_monotonic_ns`` and, since the camera reconnects, ``file``),
            required for frame or seconds columns.
        offset_ns: Wall minus monotonic time (:func:`clock_offset_ns`).

    Returns:
        ``trial``, ``attempt`` and ``onset_ns`` on the monotonic clock.

    Raises:
        ValueError: A row has no or several onset columns, a frame is
            outside the recording, or seconds are given for a recording split
            over several files by a camera reconnect.
    """
    with path.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    fps = None
    if frames is not None and frames.height > 1:
        span = frames["host_monotonic_ns"][-1] - frames["host_monotonic_ns"][0]
        fps = (frames.height - 1) / (span / 1e9)
    onsets = []
    for number, row in enumerate(rows, start=2):
        given = [
            name
            for name in ("onset_frame", "onset_video_seconds", "onset_wall_ns")
            if (row.get(name) or "").strip()
        ]
        if len(given) != 1:
            raise ValueError(f"{path}:{number}: give exactly one onset column")
        value = row[given[0]].strip()
        if given[0] == "onset_wall_ns":
            onset = int(value) - offset_ns
        else:
            if frames is None or fps is None:
                raise ValueError("Frame-based onsets need video_frames.csv")
            if (
                given[0] == "onset_video_seconds"
                and "file" in frames.columns
                and frames["file"].n_unique() > 1
            ):
                raise ValueError(
                    f"{path}:{number}: the recording is split over several "
                    "files; give onset_frame (drawn into each frame) instead"
                )
            frame = (
                int(value) if given[0] == "onset_frame" else round(float(value) * fps)
            )
            if not 0 <= frame < frames.height:
                raise ValueError(f"{path}:{number}: frame {frame} outside recording")
            onset = int(frames["host_monotonic_ns"][frame])
        onsets.append(
            {
                "trial": int(row["trial"]),
                "attempt": int(row["attempt"]),
                "onset_ns": onset,
            }
        )
    return pl.DataFrame(
        onsets, schema={"trial": pl.Int64, "attempt": pl.Int64, "onset_ns": pl.Int64}
    )


def latencies(decided: pl.DataFrame, onsets: pl.DataFrame) -> pl.DataFrame:
    """Detection latency of correctly detected falls.

    ``T_deteksi`` is the host time at which the first window at or above the
    threshold was published, ``T_awal`` the annotated onset; both are on the
    host monotonic clock, so their difference does not depend on wall-clock
    steps.

    Returns:
        Correctly detected falls with ``onset_ns``, ``detection_ns`` and
        ``latency_s`` (null without an annotation).
    """
    detected = decided.filter(
        (pl.col("target") == 1) & (pl.col("predicted") == 1)
    ).select("trial", "attempt", "activity_label", "detection_ns")
    return detected.join(onsets, on=["trial", "attempt"], how="left").with_columns(
        ((pl.col("detection_ns") - pl.col("onset_ns")) / 1e9).alias("latency_s")
    )


def _unwrap(sequence: np.ndarray) -> np.ndarray:
    """Unwrap a uint32 counter in arrival order."""
    steps = np.diff(sequence.astype(np.int64))
    steps = np.where(steps < -(2**31), steps + 2**32, steps)
    steps = np.where(steps > 2**31, steps - 2**32, steps)
    return np.concatenate(([int(sequence[0])], int(sequence[0]) + np.cumsum(steps)))


def journal_samples(capture: Path) -> pl.DataFrame:
    """Every CSI sample in a run directory's gateway journals.

    Args:
        capture: A detector run directory with ``transport/gateway/<run>/``.

    Returns:
        ``segment`` (gateway run and transmitter boot), ``receiver``,
        ``sequence`` (unwrapped per segment) and ``host_ns``, the sample's
        estimated host monotonic time (:func:`sample_times`).

    Raises:
        FileNotFoundError: No journal was found.
    """
    from fall_detection._radio_native import read_envelopes

    journals = sorted((capture / "transport/gateway").glob("*/envelopes.bin"))
    if not journals:
        raise FileNotFoundError(f"No gateway journal under {capture}")
    rows: dict[str, list] = {
        "segment": [],
        "receiver": [],
        "transmitter": [],
        "sequence": [],
        "arrival_ns": [],
    }
    for journal in journals:
        for arrival_ns, batch in read_envelopes(journal):
            segment = f"{batch.run_id}:{batch.transmitter_boot_id}"
            for record in batch.records:
                rows["segment"].append(segment)
                rows["receiver"].append(batch.receiver_mac)
                rows["transmitter"].append(record.mac)
                rows["sequence"].append(int(record.sequence))
                rows["arrival_ns"].append(int(arrival_ns))
    frame = pl.DataFrame(rows)
    transmitter = frame["transmitter"].mode().sort()[0]
    frame = frame.filter(pl.col("transmitter") == transmitter).drop("transmitter")
    parts = []
    for part in frame.partition_by("segment", maintain_order=True):
        sequence = _unwrap(part["sequence"].to_numpy())
        times = sample_times(sequence, part["arrival_ns"].to_numpy())
        parts.append(
            part.with_columns(
                pl.Series("sequence", sequence), pl.Series("host_ns", times)
            )
        )
    return pl.concat(parts).drop("arrival_ns")


def sample_times(sequence: np.ndarray, arrival_ns: np.ndarray) -> np.ndarray:
    """Host monotonic times of transmitter samples from their arrivals.

    Samples reach the host in batches, later than they were sent. The lower
    envelope of ``arrival - sequence * period`` (its minimum per 10 s of
    counter) follows the transmitter clock; a line through those minima
    gives the actual sample period, and the line is lowered until no sample
    is placed after its arrival. A constant transport delay shifts every
    sample alike, which leaves counts over intervals of seconds unchanged.

    Args:
        sequence: Unwrapped transmitter counter of one segment.
        arrival_ns: Host arrival time of each sample's batch.

    Returns:
        Estimated sample times, int64 nanoseconds.
    """
    nominal = 1e9 / SAMPLE_RATE_HZ
    residual = arrival_ns.astype(np.float64) - sequence * nominal
    bins = (sequence - sequence.min()) // (10 * SAMPLE_RATE_HZ)
    if bins.max() >= 1:
        lows = [np.flatnonzero(bins == b) for b in np.unique(bins)]
        lows = [rows[np.argmin(residual[rows])] for rows in lows]
        slope = float(np.polyfit(sequence[lows], residual[lows], 1)[0])
    else:
        slope = 0.0
    period = nominal + slope
    anchor = float(np.min(arrival_ns - sequence * period))
    return (anchor + sequence * period).astype(np.int64)


def delivery(
    samples: pl.DataFrame, intervals: Iterable[Mapping[str, Any]]
) -> pl.DataFrame:
    """Reception rate and loss ratio per receiver and interval.

    Args:
        samples: Output of :func:`journal_samples`.
        intervals: Mappings with ``start_ns``, ``end_ns`` and identifying
            fields (for example ``trial`` and ``attempt``), which are kept.

    Returns:
        One row per interval and receiver with ``seconds``, ``n_sent`` (span
        of the transmitter counter over every receiver's samples in the
        interval), ``n_received`` (unique sequence numbers of the receiver),
        ``rate_hz`` and ``loss_ratio`` (NaN when nothing was sent).
    """
    receivers = sorted(samples["receiver"].unique())
    rows = []
    for interval in intervals:
        start, end = int(interval["start_ns"]), int(interval["end_ns"])
        inside = samples.filter(
            (pl.col("host_ns") >= start) & (pl.col("host_ns") < end)
        )
        sent = 0
        for part in inside.partition_by("segment"):
            sent += int(part["sequence"].max() - part["sequence"].min() + 1)
        seconds = (end - start) / 1e9
        keys = {k: v for k, v in interval.items() if k not in ("start_ns", "end_ns")}
        for receiver in receivers:
            received = (
                inside.filter(pl.col("receiver") == receiver)
                .select("segment", "sequence")
                .unique()
                .height
            )
            rows.append(
                {
                    **keys,
                    "receiver": receiver,
                    "seconds": seconds,
                    "n_sent": sent,
                    "n_received": received,
                    "rate_hz": received / seconds if seconds > 0 else math.nan,
                    "loss_ratio": (sent - received) / sent if sent else math.nan,
                }
            )
    return pl.DataFrame(rows)


def session_delivery(samples: pl.DataFrame) -> pl.DataFrame:
    """Reception rate and loss ratio per receiver over the whole journal.

    Each segment (gateway run and transmitter boot) contributes its own
    counter span and its elapsed host time, so restarts add no gap to either.
    """
    rows = []
    for receiver in sorted(samples["receiver"].unique()):
        sent = received = 0
        seconds = 0.0
        for part in samples.partition_by("segment"):
            first, last = part["sequence"].min(), part["sequence"].max()
            span = int(last - first + 1)
            sent += span
            # Elapsed time of the segment, one estimated sample period added.
            elapsed = int(part["host_ns"].max() - part["host_ns"].min())
            seconds += elapsed / 1e9 * span / max(span - 1, 1)
            received += part.filter(pl.col("receiver") == receiver)[
                "sequence"
            ].n_unique()
        rows.append(
            {
                "receiver": receiver,
                "seconds": seconds,
                "n_sent": sent,
                "n_received": received,
                "rate_hz": received / seconds if seconds else math.nan,
                "loss_ratio": (sent - received) / sent if sent else math.nan,
            }
        )
    return pl.DataFrame(rows)
