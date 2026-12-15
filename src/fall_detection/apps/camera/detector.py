"""Live camera fall detector: pose estimation, pose windows and an ONNX model.

Frames come from a V4L2 device (the phone feed through scrcpy and
v4l2loopback) or, for a dry run, a video file paced in real time. Every read
is stamped on completion with the host monotonic clock (the clock of the CSI
detector's ``*_ns`` fields) and the wall clock, recorded to ``video.avi`` with
the times drawn into the frame, and listed in ``video_frames.csv``, so fall
onsets can be annotated on the host clock later.

YOLO11n-pose runs on the newest frame not yet processed; the chosen person
(``analysis.camera.features.choose_person``) gives the frame's raw values.
Every hop, the window that ended ``--delay-ms`` earlier is resampled and
normalised exactly as in ``04_camera_pose`` and scored by the exported model
(``artifacts/model/camera/``). Rows go to ``predictions.jsonl`` in the CSI
detector's format; a window whose steps found a frame less than
``--minimum-coverage`` of the time is ``unknown``.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import queue
import threading
import time
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from fall_detection.analysis.camera.features import (
    FEATURE_HZ,
    FEATURES,
    RAW_SIZE,
    TRACK_GAP_NS,
    choose_person,
    raw_values,
    step_coverage,
    window_features,
    window_steps,
)

OUTPUT_ROOT = Path("data/experiments/camera")
MODEL_DIR = Path("artifacts/model/camera")
WEIGHTS_DIR = Path("artifacts/notebooks/04_camera_pose/weights")


def sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def parser() -> argparse.ArgumentParser:
    """Command-line options of the camera detector."""
    result = argparse.ArgumentParser(
        prog="python -m fall_detection.apps.camera",
        description="Score pose windows of a camera feed with the exported model.",
    )
    source = result.add_mutually_exclusive_group(required=True)
    source.add_argument("--device", help="V4L2 device, e.g. /dev/video10")
    source.add_argument(
        "--source", type=Path, help="video file, read in real time (dry run)"
    )
    result.add_argument("--model-dir", type=Path, default=MODEL_DIR)
    result.add_argument(
        "--pose-weights",
        type=Path,
        help="pose estimator weights (default: the copy in --model-dir, else "
        f"{WEIGHTS_DIR})",
    )
    result.add_argument("--output-dir", type=Path, default=OUTPUT_ROOT)
    result.add_argument("--pose-device", default="cpu", help="cpu, cuda or 0, 1…")
    result.add_argument("--hop-ms", type=int, default=250)
    result.add_argument(
        "--delay-ms",
        type=int,
        default=300,
        help="score a window this long after its end, so its frames are posed",
    )
    result.add_argument("--minimum-coverage", type=float, default=0.7)
    result.add_argument("--width", type=int, help="request this capture width")
    result.add_argument("--height", type=int, help="request this capture height")
    result.add_argument("--no-record", action="store_true", help="do not save video")
    result.add_argument("--duration", type=float, help="stop after this many seconds")
    return result


class Model:
    """The exported pose model and the settings it was trained with."""

    def __init__(self, folder: Path) -> None:
        import onnxruntime as ort

        self.manifest = json.loads((folder / "manifest.json").read_text())
        path = folder / self.manifest["file"]
        if sha256(path) != self.manifest["sha256"]:
            raise ValueError(f"{path} does not match its manifest")
        if self.manifest["features"] != FEATURES:
            raise ValueError("The model's features differ from this detector's")
        if self.manifest["feature_hz"] != FEATURE_HZ:
            raise ValueError("The model's step rate differs from this detector's")
        self.id = f"{self.manifest['model']}-{self.manifest['duration_seconds']}s"
        self.duration = float(self.manifest["duration_seconds"])
        self.session = ort.InferenceSession(
            str(path), providers=["CPUExecutionProvider"]
        )

    def logit(self, features: np.ndarray) -> float:
        """Logit of one window's ``[steps, features]``."""
        output = self.session.run(["fall_logit"], {"input": features[None]})[0]
        return float(output[0])


class Capture(threading.Thread):
    """Read frames, stamp them, record them and keep the newest for posing.

    Args:
        args: ``device`` or ``source``, ``width``, ``height`` and
            ``no_record``.
        output: Folder of the recording and of ``video_frames.csv``.
        video_name: File the frames are recorded to, inside ``output``.
        first_frame: Index of the first frame read. A capture that resumes
            after an earlier one gives the next free index and appends to the
            same ``video_frames.csv``, so frame indices stay unique and equal
            to row positions across the files of one session.
    """

    def __init__(
        self,
        args: argparse.Namespace,
        output: Path,
        *,
        video_name: str = "video.avi",
        first_frame: int = 0,
    ) -> None:
        super().__init__(daemon=True)
        import cv2

        self.cv2 = cv2
        if args.device:
            self.capture = cv2.VideoCapture(args.device, cv2.CAP_V4L2)
        else:
            self.capture = cv2.VideoCapture(str(args.source))
        if not self.capture.isOpened():
            raise RuntimeError(f"Cannot open {args.device or args.source}")
        if args.width:
            self.capture.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
        if args.height:
            self.capture.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
        self.fps = self.capture.get(cv2.CAP_PROP_FPS) or 30.0
        self.paced = args.source is not None
        self.record = not args.no_record
        self.output = output
        self.video_name = video_name
        self.first_frame = first_frame
        self.first_ns: int | None = None
        self.last_ns: int | None = None
        self.latest: queue.Queue = queue.Queue(maxsize=1)
        self.stopping = threading.Event()
        self.frames = 0
        self.dropped = 0
        self.error: BaseException | None = None
        self.writer = None
        index = output / "video_frames.csv"
        resume = first_frame > 0 and index.is_file()
        self.index = index.open("a" if resume else "w", newline="")
        self.rows = csv.writer(self.index)
        if not resume:
            self.rows.writerow(["frame", "host_monotonic_ns", "wall_ns", "file"])

    def run(self) -> None:
        started = time.monotonic_ns()
        try:
            while not self.stopping.is_set():
                ok, image = self.capture.read()
                host_ns, wall_ns = time.monotonic_ns(), time.time_ns()
                if not ok:
                    break
                if self.paced:  # a file is read as fast as possible; pace it
                    due = started + int(self.frames / self.fps * 1e9)
                    while time.monotonic_ns() < due:
                        time.sleep(0.001)
                    host_ns, wall_ns = time.monotonic_ns(), time.time_ns()
                frame = self.first_frame + self.frames
                self.frames += 1
                if self.first_ns is None:
                    self.first_ns = host_ns
                self.last_ns = host_ns
                self.rows.writerow([frame, host_ns, wall_ns, self.video_name])
                self.index.flush()
                if self.record:
                    self._write(frame, host_ns, wall_ns, image)
                try:
                    self.latest.get_nowait()
                    self.dropped += 1
                except queue.Empty:
                    pass
                self.latest.put((frame, host_ns, image))
        except Exception as exc:  # noqa: BLE001 - re-raised by the main loop
            self.error = exc
        finally:
            self.capture.release()
            if self.writer is not None:
                self.writer.release()
            self.index.close()
            self.stopping.set()

    def _write(self, frame: int, host_ns: int, wall_ns: int, image: np.ndarray) -> None:
        """Record the frame with its host times drawn into a copy."""
        cv2 = self.cv2
        if self.writer is None:
            height, width = image.shape[:2]
            self.writer = cv2.VideoWriter(
                str(self.output / self.video_name),
                cv2.VideoWriter_fourcc(*"MJPG"),
                self.fps,
                (width, height),
            )
        stamp = datetime.fromtimestamp(wall_ns / 1e9, UTC).strftime("%H:%M:%S.%f")[:-3]
        text = f"frame {frame}  mono {host_ns}  UTC {stamp}"
        marked = image.copy()
        for colour, thickness in (((0, 0, 0), 4), ((255, 255, 255), 1)):
            cv2.putText(
                marked,
                text,
                (10, 28),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                colour,
                thickness,
                cv2.LINE_AA,
            )
        self.writer.write(marked)


class Poser:
    """Pose one frame and keep the tracked person's raw values."""

    def __init__(self, weights: Path, parameters: dict, device: str) -> None:
        from ultralytics import YOLO, settings

        settings.update({"sync": False})  # no usage analytics
        self.model = YOLO(str(weights))
        self.parameters = parameters
        self.device = 0 if device == "cuda" else device
        self.previous: np.ndarray | None = None
        self.previous_ns = 0

    def raw(self, image: np.ndarray, host_ns: int) -> np.ndarray:
        """Raw values of the frame's chosen person (NaN without one)."""
        result = self.model.predict(
            [image],
            imgsz=self.parameters["image_size"],
            conf=self.parameters["confidence"],
            max_det=self.parameters["max_people"],
            device=self.device,
            verbose=False,
        )[0]
        height, width = image.shape[:2]
        aspect = width / height
        boxes = _array(result.boxes.xyxyn).reshape(-1, 4)
        if len(boxes) == 0 or result.keypoints is None:
            return raw_values(None, None, None, None, None, aspect)
        confidence = _array(result.boxes.conf).reshape(-1)
        points = _array(result.keypoints.xyn).reshape(len(boxes), -1, 2)
        point_conf = _array(result.keypoints.conf).reshape(len(boxes), -1)
        recent = (
            self.previous
            if self.previous is not None and host_ns - self.previous_ns <= TRACK_GAP_NS
            else None
        )
        chosen = choose_person(boxes, confidence, recent)
        self.previous, self.previous_ns = boxes[chosen], host_ns
        return raw_values(
            boxes[chosen],
            float(confidence[chosen]),
            points[chosen, :, 0],
            points[chosen, :, 1],
            point_conf[chosen],
            aspect,
        )


def _array(value: Any) -> np.ndarray:
    if hasattr(value, "detach"):
        value = value.detach().cpu().numpy()
    return np.asarray(value, dtype=np.float32)


class Windows:
    """Posed frames of the recent past and the hop schedule."""

    def __init__(self, model: Model, args: argparse.Namespace) -> None:
        self.model = model
        self.hop_ns = args.hop_ms * 1_000_000
        self.delay_ns = args.delay_ms * 1_000_000
        self.window_ns = int(model.duration * 1e9)
        self.minimum = args.minimum_coverage
        keep = int((model.duration + 2 * args.delay_ms / 1000 + 2) * 60)
        self.host: deque[int] = deque(maxlen=keep)
        self.raw: deque[np.ndarray] = deque(maxlen=keep)
        self.next_end: int | None = None

    def add(self, host_ns: int, raw: np.ndarray) -> None:
        """Append one posed frame (frames arrive in time order)."""
        self.host.append(host_ns)
        self.raw.append(raw)
        if self.next_end is None:
            # The first window ends one window length after the first frame.
            first = host_ns + self.window_ns
            self.next_end = first - first % self.hop_ns + self.hop_ns

    def due(self, now_ns: int) -> list[int]:
        """Ends of the windows whose delay has passed, in order."""
        ends = []
        while self.next_end is not None and self.next_end + self.delay_ns <= now_ns:
            ends.append(self.next_end)
            self.next_end += self.hop_ns
        return ends

    def score(self, end_ns: int, run: str) -> dict[str, Any]:
        """One prediction row for the window ending at ``end_ns``."""
        start_ns = end_ns - self.window_ns
        finalized = time.monotonic_ns()
        row: dict[str, Any] = {
            "model_id": self.model.id,
            "run": run,
            "generation": 1,
            "start_ns": start_ns,
            "center_ns": start_ns + self.window_ns // 2,
            "end_ns": end_ns,
            "finalized_ns": finalized,
            "provider": "onnxruntime CPU",
            "front_end_updates": None,
        }
        host = np.fromiter(self.host, dtype=np.int64)
        if len(host) < 2:
            steps = np.full(
                (round(self.model.duration * FEATURE_HZ), RAW_SIZE),
                np.nan,
                np.float32,
            )
        else:
            steps = window_steps(
                host, np.stack(self.raw), start_ns, self.model.duration
            )
        coverage = float(step_coverage(steps))
        detected = float(np.nanmean(steps[:, 0] == 1)) if coverage else 0.0
        row["coverage"] = [coverage]
        row["detected_share"] = detected
        if coverage < self.minimum:
            published = time.monotonic_ns()
            return row | {
                "state": "unknown",
                "score": None,
                "logit": None,
                "error": f"frame coverage {coverage:.2f} below {self.minimum}",
                "published_ns": published,
                "timings": {"publication_age_ns": published - end_ns},
            }
        started = time.monotonic_ns()
        logit = self.model.logit(window_features(steps[None])[0])
        published = time.monotonic_ns()
        return row | {
            "state": "score",
            "score": 1 / (1 + math.exp(-logit)),
            "logit": logit,
            "error": None,
            "published_ns": published,
            "timings": {
                "inference_ns": published - started,
                "publication_age_ns": published - end_ns,
            },
        }


def run(args: argparse.Namespace) -> int:
    """Run the detector until the source ends, the duration passes or Ctrl+C."""
    model = Model(args.model_dir)
    pose = model.manifest["pose"]
    bundled = args.model_dir / pose["weights"]
    weights = args.pose_weights or (
        bundled if bundled.is_file() else WEIGHTS_DIR / pose["weights"]
    )
    if sha256(weights) != pose["weights_sha256"]:
        raise SystemExit(
            f"{weights} is not the pose estimator the model was trained on"
        )
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    output = args.output_dir / f"camera-{stamp}"
    output.mkdir(parents=True)
    (output / "detector.json").write_text(
        json.dumps(
            {
                "source": args.device or str(args.source),
                "model_dir": str(args.model_dir),
                "model": model.id,
                "model_sha256": model.manifest["sha256"],
                "pose_weights": str(weights),
                "pose_parameters": pose["parameters"],
                "pose_device": args.pose_device,
                "hop_ms": args.hop_ms,
                "delay_ms": args.delay_ms,
                "minimum_coverage": args.minimum_coverage,
                "threshold": model.manifest["threshold"],
                "record": not args.no_record,
                "clock": "host_monotonic_ns (CLOCK_MONOTONIC), wall_ns (CLOCK_REALTIME)",
                "started_monotonic_ns": time.monotonic_ns(),
                "started_wall_ns": time.time_ns(),
            },
            indent=2,
        )
        + "\n"
    )
    print("Output:", output, flush=True)
    poser = Poser(weights, pose["parameters"], args.pose_device)
    windows = Windows(model, args)
    capture = Capture(args, output)
    log = (output / "predictions.jsonl").open("a")
    posed_frames: list[int] = []
    posed: list[int] = []
    raws: list[np.ndarray] = []
    deadline = None if args.duration is None else time.monotonic() + args.duration
    capture.start()
    published = 0
    try:
        while not capture.stopping.is_set() or not capture.latest.empty():
            if deadline is not None and time.monotonic() >= deadline:
                break
            try:
                frame, host_ns, image = capture.latest.get(timeout=0.05)
            except queue.Empty:
                frame = None
            if frame is not None:
                raw = poser.raw(image, host_ns)
                windows.add(host_ns, raw)
                posed_frames.append(frame)
                posed.append(host_ns)
                raws.append(raw)
            for end_ns in windows.due(time.monotonic_ns()):
                row = windows.score(end_ns, stamp)
                log.write(json.dumps(row) + "\n")
                log.flush()
                published += 1
                if (
                    row["state"] == "score"
                    and row["score"] >= model.manifest["threshold"]
                ):
                    print(f"fall candidate: score {row['score']:.2f}", flush=True)
    except KeyboardInterrupt:
        pass
    finally:
        capture.stopping.set()
        capture.join(timeout=5)
        log.close()
        np.savez_compressed(
            output / "poses.npz",
            frame=np.asarray(posed_frames, np.int64),
            host_ns=np.asarray(posed, np.int64),
            raw=np.stack(raws) if raws else np.empty((0, RAW_SIZE), np.float32),
        )
    if capture.error is not None:
        raise capture.error
    print(
        f"{capture.frames} frames read, {len(posed)} posed "
        f"({capture.dropped} skipped while posing), {published} windows",
        flush=True,
    )
    return 0


def main() -> int:
    """Entry point of ``python -m fall_detection.apps.camera``."""
    return run(parser().parse_args())
