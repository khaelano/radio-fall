"""Camera recording for a whole session, in one isolated process.

The camera is opened once when the console opens and encoded continuously into
segment files ``video/<NNNN>.mkv`` with a frame-time index
``video/<NNNN>.frames.csv``. Frames are written only while the *gate* is open:
the engine opens it when an attempt starts and closes it shortly after the
attempt ends. Opening and closing the gate is a shared flag, so the engine
never waits for the encoder and Accept never depends on a file being finished.

Every frame is timestamped with host ``CLOCK_MONOTONIC`` when its read
completed, the clock the radio journal uses; the phone's own exposure time is
not available. Matroska stays playable when a crash cuts it short, and the
index is flushed every second.

If the camera disappears (a USB cable, ``scrcpy`` restarting), the worker
reports it and retries every second; a crashed worker process is restarted.
"""

from __future__ import annotations

import csv
import logging
import multiprocessing
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from queue import Empty
from typing import Any

from .engine import HealthReport, InputHealth, VideoSegment

LOGGER = logging.getLogger(__name__)
TIME_BASE = Fraction(1, 1_000_000)
PREVIEW_WIDTH = 480
PREVIEW_HEIGHT = 270
PREVIEW_INTERVAL_NS = 100_000_000
STALE_NS = 2_000_000_000
FRAMES_HEADER = (
    "frame_index",
    "presentation_pts",
    "time_base_num",
    "time_base_den",
    "host_read_started_monotonic_ns",
    "host_read_completed_monotonic_ns",
)


@dataclass(frozen=True)
class VideoConfig:
    """Requested camera and encoder settings.

    Attributes:
        device: V4L2 path such as ``/dev/video10``, or ``test:`` for a test
            pattern (simulation).
        width: Requested width in pixels.
        height: Requested height in pixels.
        fps: Requested frame rate.
        segment_seconds: Start a new file after this much recorded time.
        crf: x264 constant rate factor (higher is smaller).
    """

    device: str
    width: int = 1280
    height: int = 720
    fps: int = 30
    segment_seconds: float = 300.0
    crf: int = 26

    def __post_init__(self) -> None:
        if not (self.device.startswith("/dev/") or self.device == "test:"):
            raise ValueError("the camera must be a /dev/ V4L2 path")
        for value in (self.width, self.height, self.fps, self.crf):
            if type(value) is not int or value <= 0:
                raise ValueError("width, height, frame rate and crf must be positive")
        if self.width % 2 or self.height % 2 or self.fps > 120:
            raise ValueError("dimensions must be even and the frame rate at most 120")
        if self.segment_seconds <= 0:
            raise ValueError("segments must be longer than zero seconds")

    def metadata(self) -> dict[str, Any]:
        """Settings and timing caveats recorded in ``session_created``."""
        return {
            **asdict(self),
            "backend": "pyav-v4l2",
            "codec": "libx264",
            "container": "matroska",
            "timing_source": "host_monotonic_read_complete",
            "exposure_time_known": False,
            "gated": "attempt windows",
        }


@dataclass(frozen=True)
class PreviewFrame:
    """Small RGB copy of the latest camera frame."""

    width: int
    height: int
    rgb: bytes
    observed_ns: int


class _Preview:
    """One shared image slot that neither process ever waits for."""

    def __init__(self, context: Any) -> None:
        self._pixels = context.RawArray("B", PREVIEW_WIDTH * PREVIEW_HEIGHT * 3)
        self._metadata = context.RawArray("q", 3)
        self._lock = context.Lock()
        self._published_ns = 0

    def publish(self, frame: Any, observed_ns: int) -> None:
        if observed_ns - self._published_ns < PREVIEW_INTERVAL_NS:
            return
        if not self._lock.acquire(False):
            return
        try:
            scale = min(PREVIEW_WIDTH / frame.width, PREVIEW_HEIGHT / frame.height, 1)
            width = max(2, int(frame.width * scale) // 2 * 2)
            height = max(2, int(frame.height * scale) // 2 * 2)
            pixels = frame.reformat(width=width, height=height, format="rgb24")
            data = pixels.to_ndarray().tobytes()
            memoryview(self._pixels).cast("B")[: len(data)] = data
            self._metadata[:] = (width, height, observed_ns)
            self._published_ns = observed_ns
        finally:
            self._lock.release()

    def read(self, after_ns: int) -> PreviewFrame | None:
        if not self._lock.acquire(False):
            return None
        try:
            width, height, observed_ns = self._metadata
            if observed_ns <= after_ns:
                return None
            data = bytes(memoryview(self._pixels).cast("B")[: width * height * 3])
            return PreviewFrame(width, height, data, observed_ns)
        finally:
            self._lock.release()


class _Segment:
    """One open ``.mkv`` and its frame index."""

    def __init__(self, root: Path, index: int, config: VideoConfig, first: Any) -> None:
        import av

        self.index = index
        self.file = f"video/{index:04d}.mkv"
        self.frames_file = f"video/{index:04d}.frames.csv"
        (root / "video").mkdir(parents=True, exist_ok=True)
        self.output = av.open(str(root / self.file), mode="w", format="matroska")
        self.stream = self.output.add_stream(
            "libx264",
            rate=config.fps,
            options={
                "crf": str(config.crf),
                "preset": "veryfast",
                "g": str(config.fps),
                "bf": "0",
            },
        )
        self.stream.width = first.width
        self.stream.height = first.height
        self.stream.pix_fmt = "yuv420p"
        self.stream.time_base = TIME_BASE
        self.stream.codec_context.time_base = TIME_BASE
        self.index_stream = (root / self.frames_file).open(
            "w", newline="", encoding="utf-8"
        )
        self.writer = csv.writer(self.index_stream)
        self.writer.writerow(FRAMES_HEADER)
        self.count = 0
        self.first_ns: int | None = None
        self.last_ns: int | None = None
        self.flushed_ns = 0

    def write(self, frame: Any, started_ns: int, completed_ns: int) -> None:
        if self.first_ns is None:
            self.first_ns = completed_ns
        pts = (completed_ns - self.first_ns) // 1000
        if self.last_ns is not None and pts <= (self.last_ns - self.first_ns) // 1000:
            return  # never emit non-increasing timestamps
        frame = frame.reformat(format="yuv420p")
        frame.pts = pts
        frame.time_base = TIME_BASE
        for packet in self.stream.encode(frame):
            self.output.mux(packet)
        self.writer.writerow(
            (
                self.count,
                pts,
                TIME_BASE.numerator,
                TIME_BASE.denominator,
                started_ns,
                completed_ns,
            )
        )
        self.count += 1
        self.last_ns = completed_ns
        if completed_ns - self.flushed_ns > 1_000_000_000:
            self.index_stream.flush()
            self.flushed_ns = completed_ns

    def payload(self, state: str) -> dict[str, Any]:
        return {
            "index": self.index,
            "state": state,
            "file": self.file,
            "frames_file": self.frames_file,
            "frames": self.count,
            "first_ns": self.first_ns,
            "last_ns": self.last_ns,
        }

    def close(self) -> dict[str, Any]:
        try:
            for packet in self.stream.encode():
                self.output.mux(packet)
        finally:
            self.output.close()
            self.index_stream.close()
        return self.payload("closed")


def _open_source(config: VideoConfig) -> tuple[Any, Any]:
    """Return ``(container or None, frame iterator)``."""
    import av

    if config.device == "test:":
        return None, _test_pattern(config)
    source = av.open(
        config.device,
        format="video4linux2",
        options={
            "video_size": f"{config.width}x{config.height}",
            "framerate": str(config.fps),
        },
    )
    stream = source.streams.video[0]
    stream.thread_type = "SLICE"
    return source, source.decode(video=0)


def _test_pattern(config: VideoConfig) -> Any:
    import av
    import numpy as np

    period = 1 / config.fps
    image = np.zeros((config.height, config.width, 3), dtype=np.uint8)
    count = 0
    next_at = time.monotonic()
    while True:
        next_at += period
        time.sleep(max(0.0, next_at - time.monotonic()))
        image[:] = (count * 3) % 256
        image[:, (count * 8) % config.width] = 255
        count += 1
        yield av.VideoFrame.from_ndarray(image, format="rgb24")


def _worker(
    config: VideoConfig,
    root: str,
    first_index: int,
    gate: Any,
    stop: Any,
    last_frame: Any,
    events: Any,
    preview: _Preview,
) -> None:
    """Capture, encode and report until ``stop`` is set; retry a lost camera."""
    session = Path(root)
    index = first_index
    segment: _Segment | None = None

    def close_segment() -> None:
        nonlocal segment, index
        if segment is not None:
            try:
                events.put(("segment", segment.close()))
            except Exception as exc:  # noqa: BLE001 - report and continue
                events.put(("error", f"closing {segment.file}: {exc}"))
            segment = None
            index += 1

    while not stop.is_set():
        source = None
        try:
            source, frames = _open_source(config)
            events.put(("status", "ok", "camera live"))
            iterator = iter(frames)
            while True:
                started = time.monotonic_ns()
                frame = next(iterator)  # StopIteration counts as a lost camera
                completed = time.monotonic_ns()
                last_frame.value = completed
                preview.publish(frame, completed)
                if stop.is_set():
                    break
                if not gate.value:
                    continue
                if (
                    segment is not None
                    and segment.first_ns is not None
                    and (completed - segment.first_ns > config.segment_seconds * 1e9)
                ):
                    close_segment()
                if segment is None:
                    segment = _Segment(session, index, config, frame)
                    events.put(("segment", segment.payload("opened")))
                segment.write(frame, started, completed)
        except Exception as exc:  # noqa: BLE001 - camera loss is reported and retried
            events.put(("status", "error", f"camera lost: {type(exc).__name__}: {exc}"))
            close_segment()
            stop.wait(1.0)
        finally:
            if source is not None:
                try:
                    source.close()
                except Exception as exc:  # noqa: BLE001 - closing must not stop recovery
                    LOGGER.debug("camera close: %s", exc)
    close_segment()


class VideoRecorder:
    """Parent-side handle of the camera process; implements the engine's VideoPort.

    Args:
        config: Camera settings.
        root: Session folder.
        submit: Posts health and segment messages to the engine.
    """

    def __init__(
        self, config: VideoConfig, root: Path, submit: Callable[[object], None]
    ) -> None:
        self.config = config
        self.root = Path(root)
        self._submit = submit
        self._context = multiprocessing.get_context("spawn")
        self._gate = self._context.Value("b", 0, lock=False)
        self._stop = self._context.Event()
        self._last_frame = self._context.Value("q", 0, lock=False)
        self._events = self._context.Queue()
        self._preview = _Preview(self._context)
        self._process: Any = None
        self._forwarder: threading.Thread | None = None
        self._halt = threading.Event()
        self._status = InputHealth("error", "starting the camera")

    # -- engine port ------------------------------------------------------

    def set_gate(self, open_: bool) -> None:
        """Start or stop writing frames; returns immediately."""
        self._gate.value = 1 if open_ else 0

    # -- lifecycle ----------------------------------------------------------

    def start(self) -> None:
        """Start the camera process and the forwarding thread."""
        self._spawn()
        self._forwarder = threading.Thread(
            target=self._forward, name="video-forward", daemon=True
        )
        self._forwarder.start()

    def _next_index(self) -> int:
        existing = [
            int(path.stem.split(".")[0])
            for path in (self.root / "video").glob("*.mkv")
            if path.stem.split(".")[0].isdigit()
        ]
        return max(existing, default=0) + 1

    def _spawn(self) -> None:
        self._process = self._context.Process(
            target=_worker,
            args=(
                self.config,
                str(self.root),
                self._next_index(),
                self._gate,
                self._stop,
                self._last_frame,
                self._events,
                self._preview,
            ),
            name="camera-recorder",
            daemon=True,
        )
        self._process.start()

    def stop(self, timeout: float = 5.0) -> None:
        """Close the open segment and stop the process; safe to call twice."""
        self.set_gate(False)
        self._stop.set()
        self._halt.set()
        if self._forwarder is not None:
            self._forwarder.join(1.0)
        if self._process is not None:
            self._process.join(timeout)
            if self._process.is_alive():
                LOGGER.warning("camera process did not stop; terminating it")
                self._process.terminate()
                self._process.join(1.0)
        self._drain()

    def latest_preview(self, after_ns: int = 0) -> PreviewFrame | None:
        """Newest preview image after ``after_ns``, without waiting."""
        return self._preview.read(after_ns)

    # -- forwarding -----------------------------------------------------------

    def _drain(self) -> None:
        while True:
            try:
                message = self._events.get_nowait()
            except (Empty, OSError, ValueError):
                return
            if message[0] == "segment":
                self._submit(VideoSegment(message[1]))
            elif message[0] == "status":
                self._status = InputHealth(message[1], message[2])
            elif message[0] == "error":
                LOGGER.warning("camera: %s", message[1])

    def health(self, now_ns: int | None = None) -> InputHealth:
        """Camera health from the process state and the last frame time."""
        now_ns = time.monotonic_ns() if now_ns is None else now_ns
        if self._process is None or not self._process.is_alive():
            return InputHealth("error", "camera process stopped")
        age = now_ns - self._last_frame.value
        if self._status.level != "ok":
            return self._status
        if self._last_frame.value == 0 or age > STALE_NS:
            return InputHealth("error", "no camera frames")
        return InputHealth(
            "ok", f"camera live ({self.config.width}×{self.config.height})"
        )

    def _forward(self) -> None:
        last: InputHealth | None = None
        last_sent = 0.0
        while not self._halt.wait(0.25):
            self._drain()
            if (
                not self._stop.is_set()
                and self._process is not None
                and not self._process.is_alive()
            ):
                LOGGER.warning(
                    "camera process exited (%s); restarting", self._process.exitcode
                )
                self._status = InputHealth("error", "restarting the camera")
                if not self._stop.wait(1.0):
                    self._spawn()
            health = self.health()
            now = time.monotonic()
            if health != last or now - last_sent >= 1.0:
                self._submit(HealthReport("video", health))
                last, last_sent = health, now
