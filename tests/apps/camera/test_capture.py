"""Camera capture: a resumed capture continues the frame index."""

import csv
from types import SimpleNamespace

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from fall_detection.apps.camera.detector import Capture


def _video(path, frames):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (64, 48))
    for index in range(frames):
        writer.write(np.full((48, 64, 3), index * 20, np.uint8))
    writer.release()


def _run(source, output, **kwargs):
    options = SimpleNamespace(
        device=None, source=source, width=None, height=None, no_record=False
    )
    capture = Capture(options, output, **kwargs)
    capture.start()
    capture.join(timeout=10)
    assert not capture.is_alive() and capture.error is None
    return capture


def test_resumed_capture_continues_the_frame_index(tmp_path):
    source = tmp_path / "source.avi"
    _video(source, 4)
    output = tmp_path / "session"
    output.mkdir()
    first = _run(source, output)
    second = _run(
        source,
        output,
        video_name="video-2.avi",
        first_frame=first.first_frame + first.frames,
    )
    assert (first.frames, second.frames) == (4, 4)
    assert first.last_ns < second.first_ns
    with (output / "video_frames.csv").open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    # One header, row position equals the frame index, host times increase.
    assert [int(row["frame"]) for row in rows] == list(range(8))
    assert [row["file"] for row in rows] == ["video.avi"] * 4 + ["video-2.avi"] * 4
    times = [int(row["host_monotonic_ns"]) for row in rows]
    assert times == sorted(times)
    assert (output / "video.avi").is_file() and (output / "video-2.avi").is_file()
