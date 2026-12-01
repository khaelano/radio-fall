"""Camera frames selected by host time from a session's video segments."""

import io
from dataclasses import dataclass, field

import numpy as np
import pytest

from fall_detection.analysis.camera.video import (
    iter_interval_frames,
    segment_frame_times,
)

av = pytest.importorskip("av")

FRAMES = 10
HOST_START_NS = 1_000
HOST_STEP_NS = 100


def _video(count: int) -> bytes:
    """Encode ``count`` tiny grey frames whose brightness is their number."""
    buffer = io.BytesIO()
    with av.open(buffer, mode="w", format="matroska") as container:
        stream = container.add_stream("mpeg4", rate=30)
        stream.width, stream.height, stream.pix_fmt = 16, 16, "yuv420p"
        for number in range(count):
            image = np.full((16, 16, 3), number * 20, dtype=np.uint8)
            picture = av.VideoFrame.from_ndarray(image, format="rgb24")
            for packet in stream.encode(picture):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    return buffer.getvalue()


def _decoded_pts_us(video: bytes) -> list[int]:
    with av.open(io.BytesIO(video)) as container:
        stream = container.streams.video[0]
        return [
            round(float(f.pts * stream.time_base) * 1e6)
            for f in container.decode(stream)
        ]


def _index(pts_us: list[int], shift_us: int = 0) -> bytes:
    lines = [
        (
            "frame_index,presentation_pts,time_base_num,time_base_den,"
            "host_read_started_monotonic_ns,host_read_completed_monotonic_ns"
        )
    ]
    for number, pts in enumerate(pts_us):
        host = HOST_START_NS + number * HOST_STEP_NS
        lines.append(f"{number},{pts + shift_us},1,1000000,{host - 10},{host}")
    return ("\n".join(lines) + "\n").encode()


@dataclass(frozen=True)
class _Segment:
    index: int
    file: str
    frames_file: str
    first_ns: int
    last_ns: int

    def overlaps(self, start_ns: int, end_ns: int) -> bool:
        return self.first_ns < end_ns and self.last_ns >= start_ns


@dataclass
class _Session:
    files: dict[str, bytes]
    segments: list[_Segment] = field(default_factory=list)

    def read(self, relative: str) -> bytes:
        return self.files[relative]


def _session(shift_us: int = 0) -> _Session:
    video = _video(FRAMES)
    last = HOST_START_NS + (FRAMES - 1) * HOST_STEP_NS
    return _Session(
        files={
            "video/0001.mkv": video,
            "video/0001.frames.csv": _index(_decoded_pts_us(video), shift_us),
        },
        segments=[
            _Segment(1, "video/0001.mkv", "video/0001.frames.csv", HOST_START_NS, last)
        ],
    )


def test_iter_interval_frames_selects_by_host_time():
    session = _session()
    frames = list(iter_interval_frames(session, [(1_800, 5_000), (1_200, 1_500)]))
    assert [(f.interval, f.frame) for f in frames] == [
        (1, 2),
        (1, 3),
        (1, 4),
        (0, 8),
        (0, 9),
    ]
    assert [f.host_ns for f in frames] == [1_200, 1_300, 1_400, 1_800, 1_900]
    # Images are the frames themselves, not their neighbours.
    brightness = [int(f.image.mean()) for f in frames]
    assert np.allclose(brightness, [40, 60, 80, 160, 180], atol=6)
    assert segment_frame_times(session, session.segments[0]).height == FRAMES


def test_iter_interval_frames_rejects_mismatched_index():
    with pytest.raises(ValueError, match="differs from its index"):
        list(iter_interval_frames(_session(shift_us=100_000), [(1_000, 2_000)]))


def test_iter_interval_frames_rejects_overlapping_intervals():
    with pytest.raises(ValueError, match="do not overlap"):
        list(iter_interval_frames(_session(), [(1_000, 1_500), (1_400, 2_000)]))
