"""Pose estimator results as one row per detected person."""

from types import SimpleNamespace

import numpy as np
import pytest

from fall_detection.analysis.camera.poses import KEYPOINTS, POSE_SCHEMA, detect_poses
from fall_detection.analysis.camera.video import Frame


def _frame(number: int) -> Frame:
    return Frame(
        interval=0,
        segment=1,
        frame=number,
        host_ns=1_000 + number,
        image=np.zeros((2, 2, 3), np.uint8),
    )


def _result(confidences: list[float]) -> SimpleNamespace:
    count = len(confidences)
    points = np.array(confidences, np.float32)[:, None, None] * np.ones(
        (count, len(KEYPOINTS), 2), np.float32
    )
    return SimpleNamespace(
        boxes=SimpleNamespace(
            xyxyn=np.tile(np.array([0.1, 0.2, 0.3, 0.4], np.float32), (count, 1)),
            conf=np.array(confidences, np.float32),
        ),
        keypoints=None
        if count == 0
        else SimpleNamespace(xyn=points, conf=points[..., 0]),
    )


def test_detect_poses_ranks_people_and_keeps_empty_frames():
    calls = []

    def predict(images):
        calls.append(len(images))
        return [_result([0.4, 0.9]), _result([]), _result([0.7])][: len(images)]

    table = detect_poses([_frame(0), _frame(1), _frame(2)], predict, batch_size=3)
    assert calls == [3]
    assert table.schema == POSE_SCHEMA
    assert table["frame"].to_list() == [0, 0, 1, 2]
    assert table["person"].to_list() == [0, 1, None, 0]
    assert table["box_conf"].to_list() == pytest.approx([0.9, 0.4, None, 0.7])
    # Keypoints travel with their person after ranking.
    assert table["keypoint_x"][0].to_list() == pytest.approx([0.9] * len(KEYPOINTS))


def test_detect_poses_rejects_missing_results():
    with pytest.raises(ValueError, match="different number"):
        detect_poses([_frame(0), _frame(1)], lambda images: [_result([0.5])])
