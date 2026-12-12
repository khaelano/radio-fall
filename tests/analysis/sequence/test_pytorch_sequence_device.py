"""Device selection, model bundles, and evaluation for sequence training."""

import json

import numpy as np
import polars as pl
import pytest

torch = pytest.importorskip("torch")

from fall_detection.analysis.sequence.training_data import Normalizer


@pytest.mark.parametrize("device_name", ["cpu", "cuda"])
def test_evaluate_moves_inputs_and_returns_host_metrics(device_name, training_notebook):
    _evaluate = training_notebook["_evaluate"]
    if device_name == "cuda" and not torch.cuda.is_available():
        pytest.skip("NVIDIA CUDA device unavailable")
    device = torch.device(device_name)

    class Dataset:
        def batches(self, batch_size, seed=None):
            yield np.ones((2, 4), dtype=np.float32), [{"target": 0}, {"target": 1}]

    model = torch.nn.Sequential(torch.nn.Linear(4, 1), torch.nn.Flatten(0)).to(device)
    result = _evaluate(model, Dataset(), 2, device)
    assert result["windows"] == 2
    assert 0 <= result["fall_f1"] <= 1


def test_evaluate_balanced_log_loss_weights_classes_equally(training_notebook):
    class Dataset:
        def batches(self, batch_size, seed=None):
            rows = [{"target": 0}] * 3 + [{"target": 1}]
            yield np.zeros((4, 1), dtype=np.float32), rows

    class Uncertain(torch.nn.Module):
        def forward(self, x):
            return torch.zeros(len(x))

    result = training_notebook["_evaluate"](
        Uncertain(), Dataset(), 4, torch.device("cpu")
    )
    assert result["balanced_log_loss"] == pytest.approx(np.log(2))


def test_requested_cuda_fails_when_unavailable(
    tmp_path, monkeypatch, training_notebook
):
    run_cpu_training = training_notebook["train_models"]
    CpuPilotConfig = training_notebook["SequenceTrainingConfig"]
    monkeypatch.setattr(torch.cuda, "is_available", lambda: False)
    frame = pl.DataFrame(
        [
            {"duration": 2, "split": split, "dataset": "synthetic"}
            for split in ("train", "validation", "test")
        ]
    )
    frame_path = tmp_path / "split.parquet"
    frame.write_parquet(frame_path)
    normalizer = tmp_path / "normalizer.npz"
    Normalizer(np.zeros(980), np.ones(980), np.ones(980)).save(normalizer)
    with pytest.raises(RuntimeError, match="CUDA was requested"):
        run_cpu_training(
            frame_path,
            normalizer,
            tmp_path / "out",
            CpuPilotConfig(device="cuda"),
            model_kind="pcspec_gru",
        )


def _synthetic_split(tmp_path, splits):
    """Two-second 120 Hz windows, one per split name; odd windows are falls."""
    rng = np.random.default_rng(0)
    signal = rng.standard_normal((len(splits) * 240, 4, 245)).astype(np.float32)
    path = tmp_path / "signal.npy"
    np.save(path, signal)
    np.save(tmp_path / "signal.presence.npy", np.ones((len(signal), 4), dtype=bool))
    frame = pl.DataFrame(
        [
            {
                "path": str(path),
                "dataset": "synthetic",
                "duration": 2,
                "rate_hz": 120,
                "start": i * 240,
                "stop": (i + 1) * 240,
                "target": i % 2,
                "split": split,
            }
            for i, split in enumerate(splits)
        ]
    )
    frame.write_parquet(tmp_path / "split.parquet")
    Normalizer(np.zeros(980), np.ones(980), np.ones(980)).save(
        tmp_path / "normalizer.npz"
    )
    return tmp_path / "split.parquet", tmp_path / "normalizer.npz"


@pytest.mark.parametrize("kind", ["pcspec_gru", "pcspec_lstm", "pctcn"])
def test_trainer_saves_a_reloadable_checkpoint_and_caching_changes_nothing(
    tmp_path, training_notebook, kind
):
    splits = ("train",) * 2 + ("validation",) * 2 + ("test",) * 2
    frame_path, normalizer_path = _synthetic_split(tmp_path, splits)
    weights = []
    for cached in (False, True):
        config = training_notebook["SequenceTrainingConfig"](
            device="cpu",
            epochs=1,
            batch_size=2,
            hidden_size=2,
            cpu_threads=1,
            cache_front_end=cached,
        )
        output = tmp_path / f"model-{cached}"
        result = training_notebook["train_models"](
            frame_path, normalizer_path, output, config, model_kind=kind
        )
        assert result["models"][kind]["test_windows"] == 2
        weights.append(torch.load(output / f"{kind}-2s.pt", weights_only=True))
    assert all(torch.equal(weights[0][name], weights[1][name]) for name in weights[0])
    model = training_notebook["MODELS"][kind](1964, 2)
    model.load_state_dict(weights[1])
    metadata = json.loads((output / f"{kind}-2s.json").read_text())
    assert (metadata["features"], metadata["sample_rate_hz"]) == (1964, 120)
    assert (output / metadata["normalizer"]).resolve() == normalizer_path


def test_trainer_runs_without_a_test_split(tmp_path, training_notebook):
    frame_path, normalizer_path = _synthetic_split(
        tmp_path, ("train", "train", "validation", "validation")
    )
    config = training_notebook["SequenceTrainingConfig"](
        device="cpu", epochs=1, batch_size=2, hidden_size=2, cpu_threads=1
    )
    result = training_notebook["train_models"](
        frame_path, normalizer_path, tmp_path / "model", config, model_kind="pctcn"
    )
    metrics = result["models"]["pctcn"]
    assert metrics["test"] is None and metrics["test_windows"] == 0
    assert not list((tmp_path / "model").glob("*-test-predictions.parquet"))
    assert (tmp_path / "model" / metrics["validation_predictions"]).is_file()


def _pc_spectrum_window(seed: int = 0) -> torch.Tensor:
    """A 4 s window [1, 480, 1964]: low-rank motion plus noise per receiver,
    staggered 12-in-68 receiver gaps and some invalid tones."""
    generator = np.random.default_rng(seed)
    t = np.arange(480)[:, None]
    tones = np.arange(245)[None, :] / 245
    window = np.zeros((480, 1964), np.float32)
    for r in range(4):
        present = (t[:, 0] + 17 * r) % 68 >= 12
        values = (
            2 * np.sin(2 * np.pi * 3 * t / 120) * tones
            + np.sin(2 * np.pi * 37 * t / 120 + r) * (1 - tones)
            + 0.3 * generator.standard_normal((480, 245))
        )
        valid = present[:, None] & ((np.arange(245)[None, :] * 31 + t * 7) % 101 != 0)
        window[:, r * 245 : (r + 1) * 245] = np.where(valid, values, 0)
        window[:, 980 + r * 245 : 980 + (r + 1) * 245] = valid
        window[:, 1960 + r] = present
    return torch.from_numpy(window[None])


@pytest.mark.parametrize(
    "name", ["TorchPCSpectrum", "TorchPCSpectrumLSTM", "TorchPCSpectrumTCN"]
)
def test_pc_spectrum_export_head_equals_the_model(training_notebook, name):
    torch.manual_seed(0)
    # Dropout acts only in training, so the evaluation head ignores it.
    model = training_notebook[name](1964, 8, dropout=0.3)
    # Non-trivial batch norm statistics, as after training.
    model.norm.running_mean.normal_()
    model.norm.running_var.uniform_(0.5, 2.0)
    model.norm.weight.data.uniform_(0.5, 1.5)
    model.norm.bias.data.normal_()
    model.eval()
    window = _pc_spectrum_window()
    with torch.inference_mode():
        head = model.head_module().eval()
        torch.testing.assert_close(
            head(model.frame_features(window)), model(window), rtol=0, atol=1e-5
        )
    # The export holds no batch norm module: it is folded into the recurrent
    # layer, or applied as a fixed affine map before the convolutions.
    assert not any(isinstance(m, torch.nn.BatchNorm1d) for m in head.modules())


@pytest.mark.parametrize(
    "name", ["TorchPCSpectrum", "TorchPCSpectrumLSTM", "TorchPCSpectrumTCN"]
)
def test_pc_spectrum_cached_spectrum_gives_the_same_logits(training_notebook, name):
    torch.manual_seed(0)
    model = training_notebook[name](1964, 8, dropout=0.2).train()
    window = torch.cat([_pc_spectrum_window(seed) for seed in range(3)])
    with torch.no_grad():
        logp, ok = model.spectrum(window)
    # Receiver dropout draws the same numbers in both paths.
    torch.manual_seed(1)
    direct = model(window)
    torch.manual_seed(1)
    cached = model.forward_spectrum(logp, ok)
    torch.testing.assert_close(cached, direct, rtol=0, atol=0)


def test_pc_spectrum_features_match_the_native_front_end(training_notebook):
    from fall_detection._radio_native import PcSpectrumFrontEnd

    model = training_notebook["TorchPCSpectrum"](1964, 8).double().eval()
    window = _pc_spectrum_window(seed=1)
    with torch.inference_mode():
        expected = model.frame_features(window.double())[0].numpy()
    raw, updates, _ = PcSpectrumFrontEnd(480).features(window[0].numpy().tobytes())
    assert updates == ["full"] * 4
    native = np.frombuffer(raw, np.float32).reshape(expected.shape)
    np.testing.assert_allclose(native, expected, rtol=0, atol=1e-3)
    assert model.front_end["components"] == model.components
