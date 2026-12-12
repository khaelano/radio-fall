"""Pose window features shared by 07_camera_pose and the live camera detector."""

import numpy as np
import polars as pl

from fall_detection.analysis.camera.features import (
    FEATURE_HZ,
    FEATURES,
    RAW_SIZE,
    K,
    frame_arrays,
    raw_values,
    select_people,
    step_coverage,
    window_features,
    window_steps,
)

MS = 1_000_000


def detection(host_ns, person, box, confidence, segment="s1"):
    x = np.linspace(box[0], box[2], K).tolist()
    y = np.linspace(box[1], box[3], K).tolist()
    return {
        "segment_id": segment,
        "host_ns": host_ns,
        "person": person,
        "box_x1": box[0],
        "box_y1": box[1],
        "box_x2": box[2],
        "box_y2": box[3],
        "box_conf": confidence,
        "keypoint_x": x,
        "keypoint_y": y,
        "keypoint_conf": [0.9] * K,
    }


def pose_table(rows):
    """Rows with the pose table's fixed-size keypoint arrays."""
    points = pl.Array(pl.Float32, K)
    return pl.DataFrame(rows).with_columns(
        pl.col("keypoint_x", "keypoint_y", "keypoint_conf").cast(points)
    )


TRACKED = (0.1, 0.1, 0.3, 0.9)
OTHER = (0.6, 0.1, 0.8, 0.9)


def test_selection_follows_the_tracked_person_and_restarts_after_a_gap():
    table = pose_table(
        [
            detection(0, 0, TRACKED, 0.9),
            # A brighter stranger 0.5 s later: overlap keeps the participant.
            detection(500 * MS, 0, OTHER, 0.95),
            detection(500 * MS, 1, TRACKED, 0.6),
            # After more than 1 s the most confident detection wins again.
            detection(2_000 * MS, 0, OTHER, 0.95),
            detection(2_000 * MS, 1, TRACKED, 0.6),
        ]
    )
    chosen = select_people(table)
    assert chosen["box_x1"].to_list() == [0.1, 0.1, 0.6]


def test_frame_arrays_equal_the_live_per_frame_values():
    table = pose_table(
        [detection(0, 0, TRACKED, 0.9), detection(33 * MS, 0, OTHER, 0.8)]
    )
    _, raw = frame_arrays(select_people(table), aspect=16 / 9)["s1"]
    for row, values in zip(table.iter_rows(named=True), raw, strict=True):
        live = raw_values(
            np.array([row["box_x1"], row["box_y1"], row["box_x2"], row["box_y2"]]),
            row["box_conf"],
            np.array(row["keypoint_x"]),
            np.array(row["keypoint_y"]),
            np.array(row["keypoint_conf"]),
            16 / 9,
        )
        np.testing.assert_allclose(live, values, rtol=1e-6)
    assert np.isnan(raw_values(None, None, None, None, None, 1.0)[1:]).all()


def test_window_steps_take_the_nearest_frame_within_half_a_step():
    step_ns = 1e9 / FEATURE_HZ
    # Frames at every step centre except the third, plus one 60 ms off.
    host = (np.array([0.5, 1.5, 3.5, 4.5]) * step_ns).astype(np.int64)
    host = np.append(host, int(5.5 * step_ns + 60 * MS))
    raw = np.arange(len(host), dtype=np.float32)[:, None] * np.ones(RAW_SIZE)
    raw[:, 0] = 1
    steps = window_steps(host, raw.astype(np.float32), 0, 6 / FEATURE_HZ)
    assert steps[:, 1].tolist()[:2] == [0, 1]
    assert np.isnan(steps[2, 1])  # nothing within half a step
    assert steps[3, 1] == 2 and steps[4, 1] == 3
    assert np.isnan(steps[5, 1])  # 60 ms away is more than half of 66.7 ms
    assert step_coverage(steps) == 4 / 6
    features = window_features(steps[None])
    assert features.shape == (1, 6, len(FEATURES))
    assert np.isfinite(features).all() and (features[0, 2] == 0).all()
