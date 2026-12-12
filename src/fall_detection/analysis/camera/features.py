"""Pose sequence features of a window, shared by training and live inference.

Each frame keeps one person (:func:`choose_person`): the most confident
detection, or, within 1 s of the previous choice, the detection with the
highest box confidence plus overlap (IoU) with the previous box. Its raw values
(:func:`raw_values`) are the detected flag, box confidence, box centre, width
and height, and 17 keypoints' x, y and confidence, with horizontal values
multiplied by the image aspect so both axes are in image heights.

A window is resampled at :data:`FEATURE_HZ` (:func:`window_steps`): every step
takes the nearest frame within half a step, or is missing. :func:`window_features`
normalises positions per window (box centre relative to its median, lengths
divided by the median box diagonal) into the 62 model features. Absolute image
position is not used. ``04_camera_pose`` trains on these features and the live
camera detector computes them from the same functions.
"""

from __future__ import annotations

import warnings

import numpy as np
import polars as pl

from .poses import KEYPOINTS

TRACK_GAP_NS = 1_000_000_000
"""Longest gap over which a frame's choice follows the previous person."""

FEATURE_HZ = 15
KEYPOINT_MIN_CONF = 0.3
K = len(KEYPOINTS)
RAW_SIZE = 6 + 3 * K
"""Raw values per frame: detected, confidence, centre x/y, width, height, keypoints."""

FLIP = np.array([0, 2, 1, 4, 3, 6, 5, 8, 7, 10, 9, 12, 11, 14, 13, 16, 15])
"""Keypoint order after a horizontal flip (left and right swapped)."""

FEATURES = (
    ["detected", "box_conf", "centre_x", "centre_y", "width", "height", "log_aspect"]
    + [f"{k}_x" for k in KEYPOINTS]
    + [f"{k}_y" for k in KEYPOINTS]
    + [f"{k}_conf" for k in KEYPOINTS]
    + ["velocity_x", "velocity_y", "velocity_width", "velocity_height"]
)
KP_X = slice(7, 7 + K)
KP_Y = slice(7 + K, 7 + 2 * K)
KP_CONF = slice(7 + 2 * K, 7 + 3 * K)
X_LIKE = [2, *range(7, 7 + K), 58]
"""Feature columns negated by a horizontal flip."""
POSITION = [2, 3, 4, 5, *range(7, 7 + 2 * K), 58, 59, 60, 61]
"""Feature columns that scale with the person's size."""


def box_iou(box: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    """Intersection over union of one box with several (x1, y1, x2, y2)."""
    x1 = np.maximum(box[0], boxes[:, 0])
    y1 = np.maximum(box[1], boxes[:, 1])
    x2 = np.minimum(box[2], boxes[:, 2])
    y2 = np.minimum(box[3], boxes[:, 3])
    inter = np.clip(x2 - x1, 0, None) * np.clip(y2 - y1, 0, None)
    area = (box[2] - box[0]) * (box[3] - box[1])
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    return inter / np.maximum(area + areas - inter, 1e-9)


def choose_person(
    boxes: np.ndarray, confidence: np.ndarray, previous: np.ndarray | None
) -> int:
    """Index of the detection that continues the tracked person.

    Args:
        boxes: ``[people, 4]`` normalised boxes of one frame.
        confidence: ``[people]`` box confidences.
        previous: The previous frame's chosen box when it is recent enough to
            follow (see :data:`TRACK_GAP_NS`), else None.

    Returns:
        The chosen row.
    """
    score = np.asarray(confidence, dtype=float).copy()
    if previous is not None:
        score += box_iou(previous, boxes)
    return int(np.argmax(score))


def select_people(table: pl.DataFrame) -> pl.DataFrame:
    """Keep one row per frame of a pose table: the tracked person, or nulls.

    Args:
        table: Pose table with ``segment_id``, ``host_ns``, ``person``, box
            and keypoint columns (:data:`~.poses.POSE_SCHEMA` plus segment).

    Returns:
        One row per segment and frame; tracking restarts in every segment.
    """
    table = table.sort("segment_id", "host_ns", "person", nulls_last=True)
    segment = table["segment_id"].to_numpy()
    host = table["host_ns"].to_numpy()
    boxes = table.select("box_x1", "box_y1", "box_x2", "box_y2").to_numpy()
    confidence = table["box_conf"].to_numpy().astype(float)
    new = np.r_[True, (segment[1:] != segment[:-1]) | (host[1:] != host[:-1])]
    starts = np.flatnonzero(new)
    ends = np.r_[starts[1:], len(table)]
    chosen = np.empty(len(starts), dtype=np.int64)
    previous, previous_t, previous_segment = None, 0, None
    for slot, (a, b) in enumerate(zip(starts, ends, strict=True)):
        if segment[a] != previous_segment:
            previous, previous_segment = None, segment[a]
        if np.isnan(confidence[a]):  # a frame without detections has one row
            chosen[slot] = a
            continue
        recent = previous if host[a] - previous_t <= TRACK_GAP_NS else None
        chosen[slot] = a + choose_person(boxes[a:b], confidence[a:b], recent)
        previous, previous_t = boxes[chosen[slot]], host[a]
    return table[chosen]


def raw_values(
    box: np.ndarray | None,
    confidence: float | None,
    keypoint_x: np.ndarray | None,
    keypoint_y: np.ndarray | None,
    keypoint_conf: np.ndarray | None,
    aspect: float,
) -> np.ndarray:
    """Raw values of one frame's chosen person, NaN when nobody was detected.

    Args:
        box: Normalised (x1, y1, x2, y2), or None without a detection.
        confidence: Box confidence.
        keypoint_x: Normalised keypoint x (divided by the image width).
        keypoint_y: Normalised keypoint y (divided by the image height).
        keypoint_conf: Keypoint confidences.
        aspect: Image width divided by height.

    Returns:
        ``[RAW_SIZE]`` float32 values.
    """
    raw = np.full(RAW_SIZE, np.nan, dtype=np.float32)
    raw[0] = box is not None
    if box is None:
        return raw
    x1, y1, x2, y2 = box
    raw[1] = confidence
    raw[2] = (x1 + x2) / 2 * aspect
    raw[3] = (y1 + y2) / 2
    raw[4] = (x2 - x1) * aspect
    raw[5] = y2 - y1
    raw[6 : 6 + K] = np.asarray(keypoint_x) * aspect
    raw[6 + K : 6 + 2 * K] = keypoint_y
    raw[6 + 2 * K :] = keypoint_conf
    return raw


def frame_arrays(
    selected: pl.DataFrame, aspect: float
) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Per segment: frame host times and raw values of the chosen people.

    Args:
        selected: Output of :func:`select_people`.
        aspect: Image width divided by height.

    Returns:
        Segment ID to host times ``[frames]`` and raw values
        ``[frames, RAW_SIZE]``.
    """
    detected = selected["box_conf"].is_not_null().to_numpy()
    raw = np.full((len(selected), RAW_SIZE), np.nan, dtype=np.float32)
    raw[:, 0] = detected
    found = selected.filter(pl.col("box_conf").is_not_null())
    x1, y1, x2, y2 = found.select("box_x1", "box_y1", "box_x2", "box_y2").to_numpy().T
    raw[detected, 1] = found["box_conf"].to_numpy()
    raw[detected, 2] = (x1 + x2) / 2 * aspect
    raw[detected, 3] = (y1 + y2) / 2
    raw[detected, 4] = (x2 - x1) * aspect
    raw[detected, 5] = y2 - y1
    raw[detected, 6 : 6 + K] = found["keypoint_x"].to_numpy() * aspect
    raw[detected, 6 + K : 6 + 2 * K] = found["keypoint_y"].to_numpy()
    raw[detected, 6 + 2 * K :] = found["keypoint_conf"].to_numpy()
    segments = selected["segment_id"].to_numpy()
    host = selected["host_ns"].to_numpy()
    result = {}
    for segment_id in np.unique(segments):
        rows = np.flatnonzero(segments == segment_id)
        result[str(segment_id)] = (host[rows], raw[rows])
    return result


def window_steps(
    host: np.ndarray, raw: np.ndarray, start_ns: int, duration: float
) -> np.ndarray:
    """Raw values at a window's :data:`FEATURE_HZ` steps, NaN when missing.

    Args:
        host: Sorted frame host times (at least two frames).
        raw: ``[frames, RAW_SIZE]`` values in the same order.
        start_ns: Window start on the host clock.
        duration: Window length in seconds.

    Returns:
        ``[steps, RAW_SIZE]``; a step takes the nearest frame within half a
        step of its centre.
    """
    steps = round(duration * FEATURE_HZ)
    offsets_ns = ((np.arange(steps) + 0.5) / FEATURE_HZ * 1e9).astype(np.int64)
    result = np.full((steps, RAW_SIZE), np.nan, dtype=np.float32)
    times = start_ns + offsets_ns
    right = np.searchsorted(host, times).clip(1, len(host) - 1)
    left = right - 1
    nearest = np.where(
        np.abs(host[left] - times) <= np.abs(host[right] - times), left, right
    )
    near = np.abs(host[nearest] - times) <= 0.5e9 / FEATURE_HZ
    result[near] = raw[nearest[near]]
    return result


def step_coverage(steps: np.ndarray) -> np.ndarray:
    """Share of each window's steps that found a frame (person or not).

    Args:
        steps: ``[..., steps, RAW_SIZE]`` from :func:`window_steps`.

    Returns:
        ``[...]`` shares from 0 to 1.
    """
    return np.isfinite(steps[..., 0]).mean(axis=-1)


def window_features(steps: np.ndarray) -> np.ndarray:
    """Normalise raw steps per window into the 62 model features.

    Args:
        steps: ``[windows, steps, RAW_SIZE]`` from :func:`window_steps`.

    Returns:
        ``[windows, steps, len(FEATURES)]`` float32; missing steps are zero.
    """
    detected = steps[..., 0] == 1
    count = detected.sum(axis=1, keepdims=True)
    cx, cy, w, h = (steps[..., i] for i in (2, 3, 4, 5))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)  # all-NaN windows
        centre_x = np.nanmedian(np.where(detected, cx, np.nan), axis=1, keepdims=True)
        centre_y = np.nanmedian(np.where(detected, cy, np.nan), axis=1, keepdims=True)
        scale = np.nanmedian(
            np.where(detected, np.hypot(w, h), np.nan), axis=1, keepdims=True
        )
    scale = np.where(count > 0, np.maximum(scale, 1e-3), 1.0)
    centre_x = np.where(count > 0, centre_x, 0.0)
    centre_y = np.where(count > 0, centre_y, 0.0)
    out = np.zeros((*steps.shape[:2], len(FEATURES)), dtype=np.float32)
    out[..., 0] = detected
    out[..., 1] = steps[..., 1]
    out[..., 2] = (cx - centre_x) / scale
    out[..., 3] = (cy - centre_y) / scale
    out[..., 4] = w / scale
    out[..., 5] = h / scale
    out[..., 6] = np.clip(np.log(np.maximum(h, 1e-4) / np.maximum(w, 1e-4)), -3, 3)
    visible = steps[..., 6 + 2 * K :] >= KEYPOINT_MIN_CONF
    out[..., KP_X] = np.where(
        visible, (steps[..., 6 : 6 + K] - cx[..., None]) / scale[..., None], 0
    )
    out[..., KP_Y] = np.where(
        visible, (steps[..., 6 + K : 6 + 2 * K] - cy[..., None]) / scale[..., None], 0
    )
    out[..., KP_CONF] = steps[..., 6 + 2 * K :]
    both = detected[:, 1:] & detected[:, :-1]
    for column, source in zip((58, 59, 60, 61), (cx, cy, w, h), strict=True):
        delta = np.diff(source, axis=1) * FEATURE_HZ / scale
        out[:, 1:, column] = np.where(both, delta, 0)
    out[~detected] = 0
    return np.nan_to_num(out, nan=0.0, posinf=0.0, neginf=0.0)
