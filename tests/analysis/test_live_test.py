"""Live-test trial decisions, latency and radio delivery."""

import json
import math

import numpy as np
import polars as pl
import pytest

from fall_detection.analysis.live_test import (
    assign_windows,
    clock_offset_ns,
    decide_trials,
    delivery,
    final_attempts,
    latencies,
    read_onsets,
    read_predictions,
    read_trials,
    sample_times,
    session_delivery,
    trial_metrics,
)

S = 1_000_000_000
OFFSET = 1_700_000_000 * S  # wall minus monotonic


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))


def marker(event, t, **fields):
    return {"event": event, "host_monotonic_ns": t, "wall_ns": t + OFFSET, **fields}


@pytest.fixture
def markers(tmp_path):
    path = tmp_path / "trials.jsonl"
    rows = [marker("session_started", 0)]
    # Trial 1 (fall): attempt 1 invalid, attempt 2 accepted, 10-18 s.
    rows += [
        marker(
            "trial_started",
            1 * S,
            trial=1,
            attempt=1,
            scenario_id="f",
            activity_label="walk_to_fall",
            expected="fall",
        ),
        marker("trial_ended", 9 * S, trial=1, attempt=1),
        marker("trial_invalid", 12 * S, trial=1, attempt=1, reason="operator"),
        marker(
            "trial_started",
            10 * S,
            trial=1,
            attempt=2,
            scenario_id="f",
            activity_label="walk_to_fall",
            expected="fall",
        ),
        marker("trial_ended", 18 * S, trial=1, attempt=2),
        marker("trial_accepted", 20 * S, trial=1, attempt=2),
        # Trial 2 (non-fall), 30-38 s.
        marker(
            "trial_started",
            30 * S,
            trial=2,
            attempt=1,
            scenario_id="n",
            activity_label="sit_to_stand",
            expected="non_fall",
        ),
        marker("trial_ended", 38 * S, trial=2, attempt=1),
        marker("trial_accepted", 40 * S, trial=2, attempt=1),
    ]
    write_jsonl(path, rows)
    return path


def window(centre_s, score, state="score", published_s=None):
    return {
        "model_id": "pctcn-4s",
        "start_ns": int((centre_s - 2) * S),
        "center_ns": int(centre_s * S),
        "end_ns": int((centre_s + 2) * S),
        "published_ns": int((published_s or centre_s + 3.2) * S),
        "state": state,
        "score": score if state == "score" else None,
    }


def test_trials_are_read_with_status_and_the_accepted_attempt_is_kept(markers):
    trials = read_trials(markers)
    assert trials.select("trial", "attempt", "status").rows() == [
        (1, 1, "invalid"),
        (1, 2, "accepted"),
        (2, 1, "accepted"),
    ]
    assert trials["target"].to_list() == [1, 1, 0]
    assert clock_offset_ns(markers) == OFFSET


def test_trial_decision_uses_centred_windows_and_the_unknown_policy(markers, tmp_path):
    log = tmp_path / "predictions.jsonl"
    write_jsonl(
        log,
        [
            window(9.5, 0.9),  # centre before attempt 2: not part of it
            window(12, 0.3),
            window(14, 0.7, published_s=17.1),  # first alarm of trial 1
            window(16, 0.8),
            window(31, None, state="unknown"),
            window(33, None, state="unknown"),
        ],
    )
    trials = read_trials(markers)
    predictions = read_predictions(log)
    decided = final_attempts(decide_trials(assign_windows(predictions, trials), trials))
    fall = decided.filter(pl.col("trial") == 1).row(0, named=True)
    assert (fall["windows"], fall["score"], fall["predicted"]) == (3, 0.8, 1)
    assert fall["detection_ns"] == int(17.1 * S)
    quiet = decided.filter(pl.col("trial") == 2).row(0, named=True)
    # Only unknown windows: no decision, the trial is invalid for this system.
    assert not quiet["valid"] and quiet["predicted"] is None
    metrics = trial_metrics(decided)
    assert (metrics["invalid"], metrics["tp"], metrics["tn"]) == (1, 1, 0)
    as_quiet = final_attempts(
        decide_trials(assign_windows(predictions, trials), trials, unknown="non_fall")
    ).filter(pl.col("trial") == 2)
    assert as_quiet["predicted"].to_list() == [0]
    # With the overlap rule the 9.5 s window also belongs to attempt 2.
    overlap = assign_windows(predictions, trials, rule="overlap")
    assert overlap.filter(pl.col("attempt") == 2).height == 4


def test_latency_from_frame_annotations(markers, tmp_path):
    frames = pl.DataFrame(
        {"frame": [0, 1, 2], "host_monotonic_ns": [14 * S, 15 * S, 16 * S]}
    )
    onsets = tmp_path / "onsets.csv"
    onsets.write_text(
        "trial,attempt,onset_frame,onset_video_seconds,onset_wall_ns\n1,2,1,,\n"
    )
    table = read_onsets(onsets, frames, OFFSET)
    assert table["onset_ns"].to_list() == [15 * S]
    decided = pl.DataFrame(
        {
            "trial": [1],
            "attempt": [2],
            "activity_label": ["walk_to_fall"],
            "target": [1],
            "predicted": [1],
            "detection_ns": [int(17.1 * S)],
        }
    )
    assert latencies(decided, table)["latency_s"].to_list() == pytest.approx([2.1])
    onsets.write_text("trial,attempt,onset_frame,onset_wall_ns\n1,2,1,5\n")
    with pytest.raises(ValueError, match="exactly one"):
        read_onsets(onsets, frames, OFFSET)


def test_seconds_onsets_need_a_recording_in_one_file(tmp_path):
    frames = pl.DataFrame(
        {
            "frame": [0, 1, 2, 3],
            "host_monotonic_ns": [14 * S, 15 * S, 30 * S, 31 * S],
            "file": ["video.avi", "video.avi", "video-2.avi", "video-2.avi"],
        }
    )
    onsets = tmp_path / "onsets.csv"
    # A frame index stays valid across the reconnect.
    onsets.write_text("trial,attempt,onset_frame\n1,2,2\n")
    assert read_onsets(onsets, frames, OFFSET)["onset_ns"].to_list() == [30 * S]
    onsets.write_text("trial,attempt,onset_video_seconds\n1,2,1.0\n")
    with pytest.raises(ValueError, match="several files"):
        read_onsets(onsets, frames, OFFSET)


def test_sample_times_follow_the_transmitter_clock():
    period = 1e9 / 119.99  # slightly slow transmitter
    sequence = np.arange(0, 120 * 60)
    sent = 5 * S + sequence * period
    # Batches of 12 samples arrive 20-120 ms after their last sample.
    rng = np.random.default_rng(0)
    batch_end = sent[np.minimum((sequence // 12) * 12 + 11, len(sent) - 1)]
    delay = np.repeat(rng.uniform(20e6, 120e6, len(sequence) // 12 + 1), 12)
    arrival = (batch_end + delay[: len(sequence)]).astype(np.int64)
    estimate = sample_times(sequence, arrival)
    assert np.all(estimate <= arrival)
    error = estimate - sent
    assert error.max() - error.min() < 2e6  # within 2 ms over a minute


def test_delivery_counts_unique_samples_against_the_counter_span():
    rows = []
    for sequence in range(240):  # 2 s at 120 Hz
        for receiver in ("rx1", "rx2"):
            if receiver == "rx2" and sequence % 4 == 0:
                continue  # rx2 loses a quarter
            rows.append(
                {
                    "segment": "run:1",
                    "receiver": receiver,
                    "sequence": sequence,
                    "host_ns": int(sequence * S / 120),
                }
            )
    rows.append({**rows[-1]})  # a duplicate does not count twice
    samples = pl.DataFrame(rows)
    table = delivery(samples, [{"trial": 1, "start_ns": 0, "end_ns": S}])
    rx1, rx2 = table.sort("receiver").iter_rows(named=True)
    assert (rx1["n_sent"], rx1["n_received"], rx1["rate_hz"]) == (120, 120, 120.0)
    assert (rx2["n_received"], rx2["loss_ratio"]) == (90, 0.25)
    session = session_delivery(samples).sort("receiver")
    assert session["n_sent"].to_list() == [240, 240]
    assert session["seconds"][0] == pytest.approx(2.0)
    empty = delivery(samples, [{"trial": 2, "start_ns": 10 * S, "end_ns": 11 * S}])
    assert math.isnan(empty["loss_ratio"][0])
