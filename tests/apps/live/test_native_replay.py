"""Replay a recorded native capture through the Rust detector and check inputs."""

import itertools
import json
import time
from pathlib import Path

import numpy as np
import pytest

from fall_detection.apps.live import detection

ROOT = Path(__file__).resolve().parents[3]
CAPTURE = ROOT / "data/experiments/detector/native-capture-20261112-c"
MODELS = ROOT / "artifacts/model"
MODEL = "pcspec_gru-6s"
NORMALIZER = MODELS / "pcspec_gru/normalizer-6s.npz"
FRAMES = 720


def _offline_inputs(
    capture: Path,
) -> tuple[int, int, np.ndarray, np.ndarray]:
    """Recompute the aligned signed difference offline."""
    from fall_detection._radio_native import prepare_magnitude, read_envelopes

    from fall_detection.analysis.preprocessing.amplitude import hampel_subcarriers
    from fall_detection.analysis.sequence.alignment import (
        align_samples,
        sequence_offsets,
    )

    config = (capture / "radio.cgcf").read_bytes()
    receivers = [
        ":".join(f"{b:02x}" for b in config[44 + i * 6 : 50 + i * 6]) for i in range(4)
    ]
    (journal,) = (capture / "transport/gateway").iterdir()
    columns = {
        mac: {"seq": [], "i": [], "q": [], "fw": [], "dv": []} for mac in receivers
    }
    anchor = None
    for _, batch in read_envelopes(journal / "envelopes.bin"):
        for record in batch.records:
            if record.channel != config[6] or batch.receiver_mac not in columns:
                continue
            anchor = record.sequence if anchor is None else anchor
            column = columns[batch.receiver_mac]
            column["seq"].append(record.sequence)
            column["i"].append(
                np.array([int(c.real) for c in record.raw_csi], np.int16)
            )
            column["q"].append(
                np.array([int(c.imag) for c in record.raw_csi], np.int16)
            )
            column["fw"].append(bool(record.first_word_invalid))
            column["dv"].append(record.rx_state == 0)
    offsets, magnitudes = {}, {}
    for mac, column in columns.items():
        offsets[mac], _ = sequence_offsets(np.asarray(column["seq"], np.int64), anchor)
        raw = prepare_magnitude(
            np.concatenate(column["i"]).tobytes(),
            np.concatenate(column["q"]).tobytes(),
            np.cumsum([0] + [len(v) for v in column["i"]]).tolist(),
            column["fw"],
            column["dv"],
        )
        magnitudes[mac] = np.frombuffer(raw, np.float64).reshape(-1, 245)
    lowest = min(int(o.min()) for o in offsets.values())
    rounds = np.arange(lowest, max(int(o.max()) for o in offsets.values()) + 1)
    amplitude = np.full((len(rounds), 4, 245), np.nan)
    presence = np.zeros((len(rounds), 4), dtype=bool)
    for slot, mac in enumerate(receivers):
        amplitude[:, slot], _ = align_samples(offsets[mac], magnitudes[mac], rounds)
        found, _ = align_samples(offsets[mac], np.ones((len(offsets[mac]), 1)), rounds)
        presence[:, slot] = np.isfinite(found[:, 0])
    # The native history places round offsets on a grid with a 12000-round margin.
    filtered, _ = hampel_subcarriers(
        amplitude.reshape(len(rounds), 980),
        (rounds + 12_000) / 120,
        window_seconds=0.5,
        min_periods=5,
        threshold=3.0,
    )
    # As 02_preprocess: float64 difference, then float32.
    signed = np.full(filtered.shape, np.nan, np.float32)
    signed[1:] = filtered[1:] - filtered[:-1]
    # Live windows may extend past the last recorded sample.
    padding = np.full((1000, 980), np.nan, np.float32)
    signed = np.concatenate((signed, padding))
    presence = np.concatenate((presence, np.zeros((1000, 4), dtype=bool)))
    return anchor, lowest, signed, presence


@pytest.mark.skipif(
    not CAPTURE.is_dir()
    or detection.runtime_library() is None
    or not NORMALIZER.is_file(),
    reason="needs the DVC capture and models and an ONNX Runtime library",
)
def test_native_replay_matches_offline_preprocessing(tmp_path):
    from fall_detection._radio_native import NativeDetector

    from fall_detection.analysis.sequence.training_data import Normalizer

    output = tmp_path / "run"
    config = {
        "replay": {"captures": [str(CAPTURE)], "speed": 2.0},
        "model_root": str(MODELS),
        "core_library": str(detection.runtime_library()),
        "backend": "cpu",
        "models": [MODEL],
        "output_dir": str(output),
        "save_inputs": True,
        "preview": True,
    }
    detector = NativeDetector(json.dumps(config))
    detector.start()
    try:
        deadline = time.monotonic() + 60
        while json.loads(detector.health())["running"] and time.monotonic() < deadline:
            time.sleep(0.05)
        health = json.loads(detector.health())
        preview = detector.preview(MODEL)
    finally:
        detector.stop()
    assert health["state"] == "finished", health
    assert health["error"] is None
    rows = [
        json.loads(line)
        for line in (output / "predictions.jsonl").read_text().splitlines()
    ]
    # How many windows score depends on host load (late results become
    # unknown); every published row must still be well formed.
    assert rows
    for row in rows:
        if row["state"] == "score":
            assert 0 <= row["score"] <= 1
        else:
            assert row["state"] == "unknown" and row["score"] is None
            assert row["error"] in {
                "stale",
                "coverage",
                "preprocessing deadline exceeded",
            }

    anchor, lowest, signed, presence = _offline_inputs(CAPTURE)
    normalizer = Normalizer.load(NORMALIZER)
    index = [
        json.loads(line) for line in (output / "inputs.jsonl").read_text().splitlines()
    ]
    # Saved windows are [frames, 1964] each, with frames per entry.
    flat = np.fromfile(output / "inputs.f32", dtype="<f4")
    bounds = np.cumsum([0] + [entry["frames"] * 1964 for entry in index])
    assert bounds[-1] == flat.size
    tensors = [
        flat[begin:end].reshape(-1, 1964) for begin, end in itertools.pairwise(bounds)
    ]
    # Under load a newer window can replace a pending one before inference.
    assert len(index) >= len(rows)
    for entry, native in zip(index, tensors):
        frames = entry["frames"]
        start = (entry["first_sequence"] - anchor) % 2**32 - lowest
        values = signed[start : start + frames]
        mask = np.isfinite(values)
        reference = np.concatenate(
            (
                normalizer.transform(np.where(mask, values, 0), mask),
                presence[start : start + frames].astype(np.float32),
            ),
            axis=-1,
        )
        np.testing.assert_array_equal(native, reference)

    # Independent inference on the saved inputs must reproduce the Rust logits;
    # the frame features are recomputed from the saved window with the same
    # native front end, without the live stream's state.
    from fall_detection._radio_native import PcSpectrumFrontEnd

    ort = pytest.importorskip("onnxruntime")
    session = ort.InferenceSession(
        str(MODELS / "pcspec_gru" / f"{MODEL}.onnx"),
        providers=["CPUExecutionProvider"],
    )
    front_end = PcSpectrumFrontEnd(FRAMES)
    logits = {row["end_ns"]: row["logit"] for row in rows if row["state"] == "score"}
    compared = 0
    for entry, native in zip(index, tensors):
        logit = logits.get(entry["end_ns"])
        if logit is None:
            continue
        raw, _, _ = front_end.features(np.ascontiguousarray(native).tobytes())
        features = np.frombuffer(raw, np.float32).reshape(1, -1, 65)
        expected = session.run(["fall_logit"], {"input": features})[0][0]
        assert logit == pytest.approx(expected, abs=1e-4)
        compared += 1
    assert compared

    metadata, raw, model_input = preview
    metadata = json.loads(metadata)
    assert metadata["frames"] == FRAMES
    assert metadata["end_ns"] == index[-1]["end_ns"]
    magnitudes, signals = detection.preview_images(raw, model_input, FRAMES)
    assert magnitudes.shape == signals.shape == (FRAMES, 980)
    np.testing.assert_array_equal(
        np.frombuffer(model_input, dtype="<f4").reshape(FRAMES, 1964), tensors[-1]
    )
