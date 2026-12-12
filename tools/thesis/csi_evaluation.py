"""Leave-one-subject-out evaluation and final training of the CSI spectrum models.

The models, training loop and ONNX export are the cells of
``notebooks/latest/03_training.ipynb``; this driver loads them into one
in-process module instead of starting a notebook kernel per run, and only
arranges splits, tuning and records. Settings follow docs/thesis-evaluation.md:

- datasets: the four scenario sessions, the three standing sessions and
  ``empty_room`` (no ``random_activity`` or ``continuous_non_fall``);
- signed-difference input, burst-centred training and validation positives,
  the seed-42 stratified attempt split, ``KEEP_SPLIT = ()``;
- ``loso``: each round tests every attempt of one subject (with their standing
  session); the other attempts keep their training or validation share (the
  random test share joins training, about 80:20 overall), ``empty_room``
  included. Per round, model and window, a random search (seed 42) chooses a
  configuration on validation balanced log loss; the winner is retrained with
  every seed and its test windows are saved;
- ``final``: one model and window on all datasets, about 80:20 training and
  validation without a test split, the same search, then export for the live
  detector.

Run from the repository root::

    uv run --no-sync python tools/thesis/csi_evaluation.py loso
    uv run --no-sync python tools/thesis/csi_evaluation.py final \
        --model pctcn --window 4
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
import types
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import polars as pl

from fall_detection.analysis.attempt_metrics import (
    THRESHOLD,
    evaluate_run,
)
from fall_detection.analysis.sequence.training_data import (
    hold_out_dataset,
    load_sequence_index,
    restrict_positives_to_bursts,
    split_sequence_attempts,
)
from fall_detection.analysis.tuning import (
    SCORE,
    SearchSpace,
    best_configuration,
    run_search,
)

NOTEBOOK = ROOT / "notebooks/latest/03_training.ipynb"
# Settings, imports, models, registry and config, helpers, train_models,
# TONEPOOL_CONFIG; the export cell is run separately by ``final``.
DEFINITION_CELLS = (
    "8d61a44a",
    "e1d34b7d",
    "dd512d89",
    "49721a0c",
    "cf18ef59",
    "7a1c5e2b",
    "d4e7a1c3",
    "e7b4c2a9",
    "b385170d",
    "2cb98c36",
    "fb056210",
    "5b82e7d6",
)
EXPORT_CELL = "b8ae7f37"
DATASETS = (
    "khaelano",
    "akmal",
    "rafly",
    "arifki",
    "stand_khaelano",
    "stand_akmal",
    "stand_rafly",
    "empty_room",
)
ROUNDS = {
    "akmal": ("akmal", "stand_akmal"),
    "khaelano": ("khaelano", "stand_khaelano"),
    "rafly": ("rafly", "stand_rafly"),
    "arifki": ("arifki",),
}
MODELS = ("pcspec_gru", "pcspec_lstm", "pctcn")
WINDOWS = (2, 4, 6)
SEEDS = (42, 43, 44, 45, 46)
TUNING_SEED = 42
SAMPLING_SEED = 42
CONFIGURATIONS = 20
REPRESENTATION = "signed_difference"
POSITIVE_LABELS = "burst"
KEEP_SPLIT: tuple[str, ...] = ()
SPLIT_SEED = 42
TEST_FRACTION = 0.2
VALIDATION_FRACTION = 0.2
SAMPLE_RATE = 120
DATA_ROOT = ROOT / f"data/processed/amplitude_sequence/{SAMPLE_RATE}hz-{REPRESENTATION}"
BURST_ROOT = ROOT / f"data/processed/amplitude_sequence/{SAMPLE_RATE}hz"
RUN_ROOT = ROOT / "artifacts/notebooks/thesis_csi"
SPACE = SearchSpace()


def sha256(path: Path) -> str:
    """Return the SHA-256 hex digest of a file."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_notebook() -> types.ModuleType:
    """Execute the training notebook's definition cells as one module."""
    cells = {
        cell.get("id"): "".join(cell["source"])
        for cell in json.loads(NOTEBOOK.read_text())["cells"]
        if cell["cell_type"] == "code"
    }
    module = types.ModuleType("training_notebook")
    sys.modules[module.__name__] = module
    module.__dict__["__cells__"] = cells
    previous = Path.cwd()
    os.chdir(NOTEBOOK.parent)  # the notebook finds the project from its folder
    try:
        for cell_id in DEFINITION_CELLS:
            code = compile(cells[cell_id], f"03_training[{cell_id}]", "exec")
            exec(code, module.__dict__)  # noqa: S102 - project notebook
    finally:
        os.chdir(previous)
    if module.DEVICE != "cuda":
        raise SystemExit("03_training must request the CUDA device")
    return module


def base_split() -> tuple[pl.DataFrame, dict]:
    """Index every thesis dataset and split attempts as 03_training does."""
    index, sources = load_sequence_index(
        DATA_ROOT, datasets=DATASETS, durations=WINDOWS
    )
    split = split_sequence_attempts(
        index,
        seed=SPLIT_SEED,
        test_fraction=TEST_FRACTION,
        validation_fraction=VALIDATION_FRACTION,
    )
    return split, sources


def bursts() -> pl.DataFrame:
    """Main fall bursts of every thesis dataset (from the default export)."""
    return pl.concat(
        [
            pl.read_parquet(BURST_ROOT / name / "main_bursts.parquet").filter("found")
            for name in DATASETS
        ]
    )


def round_split(split: pl.DataFrame, held_out: tuple[str, ...]) -> pl.DataFrame:
    """Test on every attempt of the held-out datasets, burst-label the rest."""
    split = hold_out_dataset(split, held_out, keep_split=KEEP_SPLIT)
    return restrict_positives_to_bursts(split, bursts())


def final_split(split: pl.DataFrame) -> pl.DataFrame:
    """Every attempt in training or validation; the test share joins training.

    Positives of all three shares are burst-restricted before the test share
    becomes training, so no split is left without its class check.
    """
    split = restrict_positives_to_bursts(
        split, bursts(), splits=("train", "validation", "test")
    )
    return split.with_columns(
        pl.when(pl.col("split") == "test")
        .then(pl.lit("train"))
        .otherwise(pl.col("split"))
        .alias("split")
    )


def attempt_counts(
    split: pl.DataFrame, round_name: str
) -> tuple[list[dict], list[dict]]:
    """Test attempts per window length, and attempts without a window."""
    held = split.filter(pl.col("split") == "test")
    attempts = held.select("dataset", "group", "activity_label", "target").unique(
        "group"
    )
    counts, missing = [], []
    for window in WINDOWS:
        present = set(held.filter(pl.col("duration") == window)["group"])
        part = attempts.filter(pl.col("group").is_in(list(present)))
        counts.append(
            {
                "round": round_name,
                "window": window,
                "test_attempts": part.height,
                "falls": int(part["target"].sum()),
                "non_falls": int((part["target"] == 0).sum()),
                "missing": attempts.height - part.height,
            }
        )
        for row in attempts.filter(~pl.col("group").is_in(list(present))).iter_rows(
            named=True
        ):
            missing.append({"round": round_name, "window": window, **row})
    return counts, missing


def configuration(nb: types.ModuleType, window: int, settings: dict, args) -> object:
    """TONEPOOL_CONFIG with one window, seed and set of tuned values."""
    return replace(
        nb.TONEPOOL_CONFIG,
        duration=window,
        seed=settings["seed"],
        learning_rate=settings["learning_rate"],
        hidden_size=settings["hidden_size"],
        dropout=settings["dropout"],
        epochs=args.epochs,
        cache_front_end=True,
    )


def train(
    nb: types.ModuleType,
    split_path: Path,
    normalizer: Path,
    output: Path,
    kind: str,
    config: object,
) -> dict:
    """Train one model with 03_training's loop, or reuse a finished run."""
    metrics_path = output / "metrics.json"
    if metrics_path.is_file():
        return json.loads(metrics_path.read_text())
    started = perf_counter()
    result = nb.train_models(
        split_path,
        normalizer,
        output,
        config,
        model_kind=kind,
        data_root=DATA_ROOT,
        model_output=output,
    )
    print(
        f"  trained {os.path.relpath(output, ROOT)} "
        f"in {perf_counter() - started:.0f} s",
        flush=True,
    )
    return result


def validation_score(result: dict, kind: str) -> float:
    """Validation balanced log loss of the kept checkpoint (NaN epochs skipped)."""
    losses = [
        epoch["validation_balanced_log_loss"]
        for epoch in result["models"][kind]["history"]
    ]
    finite = [loss for loss in losses if math.isfinite(loss)]
    return float(min(finite)) if finite else math.nan


def tune(
    nb: types.ModuleType,
    split_path: Path,
    normalizer: Path,
    folder: Path,
    kind: str,
    window: int,
    configurations: list[dict],
    args,
) -> dict:
    """Random search on validation data with the tuning seed; return the best."""

    def run(index: int, values: dict) -> float:
        config = configuration(nb, window, {**values, "seed": TUNING_SEED}, args)
        output = folder / "tuning" / f"{index:02d}"
        try:
            result = train(nb, split_path, normalizer, output, kind, config)
        except FileNotFoundError:
            if (output / f"{kind}-{window}s.pt").exists():
                raise
            # No epoch reached a finite validation loss, so 03_training kept no
            # checkpoint; the configuration is recorded as NaN and cannot win.
            print(f"  WARNING: configuration {index} kept no checkpoint", flush=True)
            return math.nan
        return validation_score(result, kind)

    records = run_search(configurations, run)
    pl.DataFrame(records).write_csv(folder / "tuning.csv")
    best = best_configuration(records)
    (folder / "best.json").write_text(json.dumps(best, indent=2) + "\n")
    print(
        f"  best configuration {best['configuration']}: {SCORE} {best[SCORE]:.4f}",
        flush=True,
    )
    return best


def write_manifest(run: Path, mode: str, args, sources: dict, extra: dict) -> None:
    """Record settings, inputs and the configurations of a run."""
    manifest = run / "manifest.json"
    if manifest.is_file():
        # A resumed run keeps its settings; record the code that continues it.
        stored = json.loads(manifest.read_text())
        stored.setdefault("resumed", []).append(
            {
                "at": datetime.now(UTC).isoformat(),
                "notebook_sha256": sha256(NOTEBOOK),
                "finished_trainings": len(list(run.glob("**/metrics.json"))),
            }
        )
        manifest.write_text(json.dumps(stored, indent=2) + "\n")
        return
    manifest.write_text(
        json.dumps(
            {
                "mode": mode,
                "created": datetime.now(UTC).isoformat(),
                "notebook": str(NOTEBOOK.relative_to(ROOT)),
                "notebook_sha256": sha256(NOTEBOOK),
                "datasets": list(DATASETS),
                "representation": REPRESENTATION,
                "positive_labels": POSITIVE_LABELS,
                "keep_split": list(KEEP_SPLIT),
                "split_seed": SPLIT_SEED,
                "test_fraction": TEST_FRACTION,
                "validation_fraction": VALIDATION_FRACTION,
                "threshold": THRESHOLD,
                "tuning_seed": TUNING_SEED,
                "sampling_seed": SAMPLING_SEED,
                "search_space": SPACE.describe(),
                "configurations": SPACE.sample(args.configurations, SAMPLING_SEED),
                "epochs": args.epochs,
                "sources": sources,
                **extra,
            },
            indent=2,
        )
        + "\n"
    )


def stored_configurations(run: Path, args) -> list[dict]:
    """The run's sampled configurations; a resumed run must ask for as many."""
    stored = json.loads((run / "manifest.json").read_text())
    if len(stored["configurations"]) != args.configurations:
        raise SystemExit(
            f"{run} was sampled with {len(stored['configurations'])} configurations"
        )
    if stored["epochs"] != args.epochs:
        raise SystemExit(f"{run} was trained with {stored['epochs']} epochs")
    return stored["configurations"]


def prepare_round(
    nb: types.ModuleType, folder: Path, split: pl.DataFrame, windows: tuple[int, ...]
) -> tuple[Path, Path, dict[int, Path]]:
    """Write a round's full and tuning splits and fit its normalizers."""
    folder.mkdir(parents=True, exist_ok=True)
    split_path = folder / "window_split.parquet"
    tuning_path = folder / "tuning_split.parquet"
    if not split_path.is_file():
        split.write_parquet(split_path)
        # The held-out subject never enters tuning: its windows are absent.
        split.filter(pl.col("split") != "test").write_parquet(tuning_path)
    stored = pl.read_parquet(split_path)
    normalizers = {}
    for window in windows:
        path = folder / f"normalizer-{window}s.npz"
        if not path.is_file():
            nb.fit_normalizer(
                stored.filter(pl.col("duration") == window), nb.SegmentStore()
            ).save(path)
        normalizers[window] = path
    return split_path, tuning_path, normalizers


def loso(args) -> None:
    """Train, tune and test every round, model, window and seed requested."""
    nb = load_notebook()
    run = (
        args.run or RUN_ROOT / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    ).resolve()
    run.mkdir(parents=True, exist_ok=True)
    print("Run:", run, flush=True)
    split, sources = base_split()
    write_manifest(
        run,
        "loso",
        args,
        sources,
        {
            "rounds": {name: list(ROUNDS[name]) for name in args.rounds},
            "models": list(args.models),
            "windows": list(args.windows),
            "seeds": list(args.seeds),
            "base_config": asdict(nb.TONEPOOL_CONFIG),
        },
    )
    configurations = stored_configurations(run, args)
    counts, missing, rows, scenarios = [], [], [], []
    for round_name in args.rounds:
        held = ROUNDS[round_name]
        part = round_split(split, held)
        folder = run / round_name
        split_path, tuning_path, normalizers = prepare_round(
            nb, folder, part, args.windows
        )
        if not pl.read_parquet(split_path).equals(part):
            raise SystemExit(f"{split_path} differs from the current split")
        round_counts, round_missing = attempt_counts(part, round_name)
        counts += round_counts
        missing += round_missing
        for window in args.windows:
            for kind in args.models:
                combo = folder / f"{window}s" / kind
                combo.mkdir(parents=True, exist_ok=True)
                print(f"{round_name} {window}s {kind}: tuning", flush=True)
                best = tune(
                    nb,
                    tuning_path,
                    normalizers[window],
                    combo,
                    kind,
                    window,
                    configurations,
                    args,
                )
                for seed in args.seeds:
                    config = configuration(nb, window, {**best, "seed": seed}, args)
                    output = combo / f"seed-{seed}"
                    result = train(
                        nb, split_path, normalizers[window], output, kind, config
                    )
                    if seed == TUNING_SEED:
                        drift = abs(validation_score(result, kind) - best[SCORE])
                        if drift > 1e-6:
                            print(
                                f"  WARNING: seed {seed} retrain differs from its "
                                f"tuning run by {drift:.3g} validation loss",
                                flush=True,
                            )
                    predictions = pl.read_parquet(
                        output / result["models"][kind]["test_predictions"]
                    )
                    summary, attempts, errors = evaluate_run(predictions)
                    attempts.write_parquet(output / "attempts.parquet")
                    key = {
                        "system": "csi",
                        "model": kind,
                        "window": window,
                        "subject": round_name,
                        "seed": seed,
                    }
                    rows.append(
                        {
                            **key,
                            "configuration": best["configuration"],
                            "learning_rate": best["learning_rate"],
                            "hidden_size": best["hidden_size"],
                            "dropout": best["dropout"],
                            **summary,
                        }
                    )
                    scenarios += [{**key, **row} for row in errors.to_dicts()]
                    if summary["undefined"]:
                        print(f"  undefined rates: {summary['undefined']}", flush=True)
        pl.DataFrame(rows).write_csv(run / "runs.csv")
        pl.DataFrame(scenarios).write_csv(run / "scenario_errors.csv")
    pl.DataFrame(counts).write_csv(run / "attempt_counts.csv")
    pl.DataFrame(
        missing,
        schema={
            "round": pl.String,
            "window": pl.Int64,
            "dataset": pl.String,
            "group": pl.String,
            "activity_label": pl.String,
            "target": pl.Int64,
        },
    ).write_csv(run / "missing_attempts.csv")
    print(pl.DataFrame(counts))
    print("done:", run, flush=True)


def final(args) -> None:
    """Tune and train one model on every dataset, then export it."""
    nb = load_notebook()
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    run = (args.run or RUN_ROOT / f"final-{stamp}").resolve()
    run.mkdir(parents=True, exist_ok=True)
    print("Run:", run, flush=True)
    split, sources = base_split()
    part = final_split(split)
    write_manifest(
        run,
        "final",
        args,
        sources,
        {
            "model": args.model,
            "window": args.window,
            "deployed_seed": TUNING_SEED,
            "model_root": str(args.model_root),
            "base_config": asdict(nb.TONEPOOL_CONFIG),
        },
    )
    configurations = stored_configurations(run, args)
    # 03_training's layout, so its export cell reads this run unchanged.
    split_path = run / "window_split.parquet"
    if not split_path.is_file():
        part.write_parquet(split_path)
    full = run / "full"
    full.mkdir(exist_ok=True)
    normalizer = full / f"normalizer-{args.window}s.npz"
    if not normalizer.is_file():
        nb.fit_normalizer(
            part.filter(pl.col("duration") == args.window), nb.SegmentStore()
        ).save(normalizer)
    best = tune(
        nb,
        split_path,
        normalizer,
        run / "search",
        args.model,
        args.window,
        configurations,
        args,
    )
    config = configuration(nb, args.window, {**best, "seed": TUNING_SEED}, args)
    target = full / f"{args.window}s" / args.model
    result = train(nb, split_path, normalizer, target, args.model, config)
    print(
        "Deployed checkpoint validation loss:",
        validation_score(result, args.model),
        flush=True,
    )
    export(nb, run, args)


def export(nb: types.ModuleType, run: Path, args) -> None:
    """Run 03_training's export cell on the final run."""
    source = nb.__dict__["__cells__"][EXPORT_CELL]
    old = 'LATEST_MODELS = PROJECT_ROOT / "artifacts/model"'
    if source.count(old) != 1:
        raise SystemExit("The export cell's model root changed; update this driver")
    source = source.replace(old, f"LATEST_MODELS = Path({str(args.model_root)!r})")
    nb.__dict__.update(
        PYTORCH_RUN=run,
        RUN_FULL_TRAINING=True,
        RUN_PILOT=False,
        DURATIONS=(args.window,),
        HELD_OUT_SESSION=None,
        REPRESENTATION=REPRESENTATION,
    )
    exec(compile(source, f"03_training[{EXPORT_CELL}]", "exec"), nb.__dict__)  # noqa: S102


def main() -> None:
    """Parse the command line and run one mode."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("loso", "final"):
        mode = modes.add_parser(name)
        mode.add_argument("--run", type=Path, help="resume or reuse this run directory")
        mode.add_argument("--configurations", type=int, default=CONFIGURATIONS)
        mode.add_argument("--epochs", type=int, default=30)
    loso_parser = modes.choices["loso"]
    loso_parser.add_argument(
        "--rounds", nargs="+", choices=list(ROUNDS), default=list(ROUNDS)
    )
    loso_parser.add_argument("--models", nargs="+", choices=MODELS, default=MODELS)
    loso_parser.add_argument(
        "--windows", nargs="+", type=int, choices=WINDOWS, default=WINDOWS
    )
    loso_parser.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    final_parser = modes.choices["final"]
    final_parser.add_argument("--model", choices=MODELS, required=True)
    final_parser.add_argument("--window", type=int, choices=WINDOWS, required=True)
    final_parser.add_argument(
        "--model-root",
        type=Path,
        default=ROOT / "artifacts/model",
        help="publish the bundle here (default: the live detector's)",
    )
    args = parser.parse_args()
    if args.configurations < 1 or args.epochs < 1:
        parser.error("--configurations and --epochs must be positive")
    (loso if args.mode == "loso" else final)(args)


if __name__ == "__main__":
    main()
