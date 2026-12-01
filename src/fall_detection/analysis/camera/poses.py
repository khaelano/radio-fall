"""Body poses of camera frames as one table row per detected person.

The estimator is passed in as a ``predict`` callable, so this module does not
import a model library. Results follow the Ultralytics pose layout: per frame,
``boxes.xyxyn`` and ``boxes.conf`` for the people found and
``keypoints.xyn`` and ``keypoints.conf`` for their 17 COCO keypoints, with
coordinates divided by the image width and height.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Any

import numpy as np
import polars as pl

from .video import Frame

KEYPOINTS = (
    "nose",
    "left_eye",
    "right_eye",
    "left_ear",
    "right_ear",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_wrist",
    "right_wrist",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
)
_POINTS = pl.Array(pl.Float32, len(KEYPOINTS))
POSE_SCHEMA = {
    "interval": pl.Int32,
    "segment": pl.Int32,
    "frame": pl.Int32,
    "host_ns": pl.Int64,
    "person": pl.Int8,
    "box_x1": pl.Float32,
    "box_y1": pl.Float32,
    "box_x2": pl.Float32,
    "box_y2": pl.Float32,
    "box_conf": pl.Float32,
    "keypoint_x": _POINTS,
    "keypoint_y": _POINTS,
    "keypoint_conf": _POINTS,
}


def _array(value: Any) -> np.ndarray:
    """Convert a tensor or array-like result field to a float32 array."""
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.asarray(value, dtype=np.float32)


def pose_rows(frame: Frame, result: Any) -> list[dict[str, Any]]:
    """Turn one frame's estimator result into table rows.

    Args:
        frame: The decoded frame the result belongs to.
        result: Pose result with ``boxes`` and ``keypoints`` (see module).

    Returns:
        One row per person, ranked by box confidence from 0, or a single row
        with null person fields when nobody was found, so every frame appears.

    Raises:
        ValueError: If keypoints are missing or do not match the boxes.
    """
    base = {
        "interval": frame.interval,
        "segment": frame.segment,
        "frame": frame.frame,
        "host_ns": frame.host_ns,
    }
    boxes = _array(result.boxes.xyxyn).reshape(-1, 4)
    if len(boxes) == 0:
        return [{**base, **{name: None for name in list(POSE_SCHEMA)[4:]}}]
    if result.keypoints is None:
        raise ValueError("Pose result without keypoints")
    confidence = _array(result.boxes.conf).reshape(-1)
    points = _array(result.keypoints.xyn).reshape(len(boxes), len(KEYPOINTS), 2)
    point_conf = _array(result.keypoints.conf).reshape(len(boxes), len(KEYPOINTS))
    rows = []
    for rank, person in enumerate(np.argsort(-confidence, kind="stable")):
        x1, y1, x2, y2 = boxes[person]
        rows.append(
            {
                **base,
                "person": rank,
                "box_x1": float(x1),
                "box_y1": float(y1),
                "box_x2": float(x2),
                "box_y2": float(y2),
                "box_conf": float(confidence[person]),
                "keypoint_x": points[person, :, 0].tolist(),
                "keypoint_y": points[person, :, 1].tolist(),
                "keypoint_conf": point_conf[person].tolist(),
            }
        )
    return rows


def detect_poses(
    frames: Iterable[Frame],
    predict: Callable[[list[np.ndarray]], Sequence[Any]],
    *,
    batch_size: int = 32,
) -> pl.DataFrame:
    """Run a pose estimator over frames in batches.

    Args:
        frames: Decoded frames, for example from
            :func:`~fall_detection.analysis.camera.video.iter_interval_frames`.
        predict: Maps a list of images to one pose result per image, in order.
        batch_size: Images per ``predict`` call.

    Returns:
        Rows as described by :func:`pose_rows`, with :data:`POSE_SCHEMA`.

    Raises:
        ValueError: If ``predict`` returns a different number of results.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be at least one")
    rows: list[dict[str, Any]] = []
    batch: list[Frame] = []

    def flush() -> None:
        results = predict([item.image for item in batch])
        if len(results) != len(batch):
            raise ValueError("predict returned a different number of results")
        for item, result in zip(batch, results):
            rows.extend(pose_rows(item, result))
        batch.clear()

    for frame in frames:
        batch.append(frame)
        if len(batch) == batch_size:
            flush()
    if batch:
        flush()
    return pl.DataFrame(rows, schema=POSE_SCHEMA)
