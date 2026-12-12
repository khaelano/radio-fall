"""Explain the offline results from the runs' saved test windows; trains nothing.

Post-hoc checks for the evaluation report, beside ``aggregate.py``'s tables:

- ``runs_extended.csv``: per run, the attempt rates, ROC AUC, the accuracy at the
  best threshold on the test attempts (an upper bound, not a result), and the
  rates when every attempt keeps only its action-cue windows (``cue_``);
- ``per_subject_extended.csv`` and ``combinations_extended.csv``: their means over
  seeds, then over subjects;
- ``selected_attempts.parquet``: every attempt of the selected models, per seed,
  with the phase of its highest window;
- ``errors_activity_subject.csv``, ``false_alarm_phase.csv``,
  ``false_alarm_windows.csv``, ``seeds_wrong.csv`` and ``confidence.csv``: where
  and how often the selected models fail;
- ``matched_per_subject.csv`` and ``paired.csv``: both systems on the same
  attempts (``paired`` takes the majority of the seeds);
- ``nested_selection.csv``: the selection repeated without the tested subject;
- ``tuning.csv``: the tuning scores behind each combination.

Run from the repository root::

    uv run --no-sync python tools/thesis/report_analysis.py \
        --csi artifacts/notebooks/thesis_csi/<run> \
        --camera artifacts/notebooks/04_camera_pose/<run> \
        --selection artifacts/notebooks/thesis_csi/<aggregate>/selection.json \
        --output <dir>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import numpy as np
import polars as pl

from fall_detection.analysis.attempt_metrics import (
    RATES,
    SELECTION_METRICS,
    THRESHOLD,
    evaluate_run,
)

EXPORT = ROOT / "data/processed/amplitude_sequence/120hz"
SUBJECTS = {
    "csi": ("akmal", "khaelano", "rafly", "arifki"),
    "camera": ("khaelano", "rafly", "arifki"),
}
MODELS = {
    "csi": ("pcspec_gru", "pcspec_lstm", "pctcn"),
    "camera": ("pose_gru", "pose_lstm", "pose_tcn"),
}
WINDOWS = (2, 4, 6)
SEEDS = (42, 43, 44, 45, 46)
WINDOW_KEY = ("dataset", "segment_id", "start", "stop")
RUN_KEY = ("system", "subject", "model", "window", "seed")


def load_windows(
    runs: dict[str, Path], system: str, subject: str, model: str, window: int, seed: int
) -> pl.DataFrame:
    """Read one run's test windows in either system's layout."""
    folder = runs[system] / subject / f"{window}s" / model
    if system == "csi":
        path = folder / f"seed-{seed}" / f"{model}-{window}s-test-predictions.parquet"
    else:
        path = folder / f"seed-{seed}-test-predictions.parquet"
    return pl.read_parquet(path).with_columns(pl.col("probability").cast(pl.Float64))


def load_phases() -> pl.DataFrame:
    """Phase at the centre of every exported window."""
    names = [*SUBJECTS["csi"], "stand_akmal", "stand_khaelano", "stand_rafly"]
    return pl.concat(
        [
            pl.read_parquet(EXPORT / name / "window_index.parquet").select(
                pl.lit(name).alias("dataset"), *WINDOW_KEY[1:], "center_phase"
            )
            for name in names
        ]
    )


def with_phase(windows: pl.DataFrame, phases: pl.DataFrame) -> pl.DataFrame:
    """Add ``center_phase`` to test windows.

    Raises:
        ValueError: If a window is not in the export exactly once.
    """
    joined = windows.join(phases, on=WINDOW_KEY, how="left")
    if joined.height != windows.height or joined["center_phase"].null_count():
        raise ValueError("Test windows do not match the exported window index")
    return joined


def roc_auc(target: np.ndarray, score: np.ndarray) -> float:
    """Probability that a fall scores above a non-fall; ties count half."""
    falls, others = score[target == 1][:, None], score[target == 0]
    return float((falls > others).mean() + 0.5 * (falls == others).mean())


def extended_run(windows: pl.DataFrame) -> dict[str, float]:
    """Rates, AUC, best-threshold accuracy and action-cue rates of one run."""
    rates, attempts, _ = evaluate_run(windows)
    cue_rates, cue, _ = evaluate_run(windows.filter(pl.col("center_phase") == "action"))
    target, score = attempts["target"].to_numpy(), attempts["score"].to_numpy()
    thresholds = np.unique(np.append(score, 2.0))  # 2 calls nothing a fall
    return {
        **{name: rates[name] for name in RATES},
        "auc": roc_auc(target, score),
        "best_threshold_accuracy": max(
            float(((score >= t) == target).mean()) for t in thresholds
        ),
        "majority_accuracy": float((target == 0).mean()),
        "attempts": attempts.height,
        "cue_attempts": cue.height,
        **{f"cue_{name}": cue_rates[name] for name in RATES},
    }


def selected_attempts(
    runs: dict[str, Path], selected: dict[str, tuple[str, int]], phases: pl.DataFrame
) -> pl.DataFrame:
    """One row per system, seed and attempt of the selected models."""
    parts = []
    for system, (model, window) in selected.items():
        for subject in SUBJECTS[system]:
            for seed in SEEDS:
                windows = with_phase(
                    load_windows(runs, system, subject, model, window, seed), phases
                )
                parts.append(
                    windows.sort("probability", descending=True)
                    .group_by("group", maintain_order=True)
                    .agg(
                        pl.col("target", "activity_label").first(),
                        pl.col("probability").first().alias("score"),
                        pl.col("center_phase").first().alias("top_phase"),
                        pl.len().alias("windows"),
                    )
                    .with_columns(
                        pl.lit(system).alias("system"),
                        pl.lit(subject).alias("subject"),
                        pl.lit(seed).alias("seed"),
                    )
                )
    fall = pl.col("score") >= THRESHOLD
    return pl.concat(parts).with_columns(
        (fall != (pl.col("target") == 1)).alias("wrong")
    )


def error_tables(attempts: pl.DataFrame) -> dict[str, pl.DataFrame]:
    """Where the selected models fail; counts are means over the seeds."""
    per_seed = pl.len() / len(SEEDS)
    alarms = attempts.filter((pl.col("target") == 0) & pl.col("wrong"))
    confident = (
        pl.when(pl.col("target") == 0)
        .then(pl.col("score") >= 0.9)
        .otherwise(pl.col("score") <= 0.1)
    )
    repeated = attempts.group_by("system", "subject", "group", "target").agg(
        pl.col("wrong").sum().alias("seeds_wrong")
    )
    csi, camera = (
        repeated.filter(pl.col("system") == s)
        .select(
            "subject",
            "group",
            "target",
            (pl.col("seeds_wrong") > len(SEEDS) / 2).alias(s),
        )
        .sort("group")
        for s in ("csi", "camera")
    )
    c, k = pl.col("csi"), pl.col("camera")
    return {
        "errors_activity_subject": attempts.group_by(
            "system", "target", "activity_label", "subject"
        )
        .agg(pl.col("wrong").mean())
        .pivot(
            on="subject", index=["system", "target", "activity_label"], values="wrong"
        )
        .select("system", "target", "activity_label", *SUBJECTS["csi"])
        .sort("system", "target", "activity_label"),
        "false_alarm_phase": alarms.group_by("system", "subject", "top_phase")
        .agg(per_seed.alias("false_alarms"))
        .sort("system", "subject", "top_phase"),
        "false_alarm_windows": attempts.group_by("system", "subject", "target")
        .agg(pl.col("windows").mean(), pl.col("wrong").mean().alias("error_rate"))
        .sort("system", "subject", "target"),
        "seeds_wrong": repeated.group_by("system", "target", "seeds_wrong")
        .agg(pl.len().alias("attempts"))
        .sort("system", "target", "seeds_wrong"),
        "confidence": attempts.filter("wrong")
        .group_by("system", "target")
        .agg(per_seed.alias("errors"), confident.mean().alias("confident"))
        .sort("system", "target"),
        "paired": csi.join(camera, on=["subject", "group", "target"])
        .group_by("subject", "target")
        .agg(
            pl.len().alias("attempts"),
            (~c & ~k).sum().alias("both_right"),
            (c & ~k).sum().alias("only_csi_wrong"),
            (~c & k).sum().alias("only_camera_wrong"),
            (c & k).sum().alias("both_wrong"),
        )
        .sort("subject", "target"),
    }


def matched_results(
    runs: dict[str, Path], selected: dict[str, tuple[str, int]]
) -> pl.DataFrame:
    """Seed means of both selected models on the attempts both tested."""
    rows = []
    for subject in SUBJECTS["camera"]:
        for seed in SEEDS:
            windows = {
                s: load_windows(runs, s, subject, *selected[s], seed) for s in selected
            }
            shared = set(windows["csi"]["group"]) & set(windows["camera"]["group"])
            for system, frame in windows.items():
                rates, attempts, _ = evaluate_run(
                    frame.filter(pl.col("group").is_in(list(shared)))
                )
                rows.append(
                    {
                        "system": system,
                        "subject": subject,
                        "attempts": attempts.height,
                        **{name: rates[name] for name in RATES},
                    }
                )
    return pl.DataFrame(rows).group_by("system", "subject", maintain_order=True).mean()


def nested_selection(per_subject: pl.DataFrame) -> pl.DataFrame:
    """Select on the other subjects, then report the held-out one.

    Uses ``aggregate.py``'s wins; unlike there, accuracy breaks a tie.
    """
    rows = []
    for system, subjects in SUBJECTS.items():
        results = per_subject.filter(pl.col("system") == system)
        for subject in subjects:
            means = (
                results.filter(pl.col("subject") != subject)
                .group_by("model", "window")
                .agg(pl.col(SELECTION_METRICS).mean())
                .with_columns(
                    pl.sum_horizontal(
                        pl.col(m) >= pl.col(m).max() - 1e-12 for m in SELECTION_METRICS
                    ).alias("wins")
                )
                .sort("wins", "accuracy", descending=True)
            )
            rows.append(
                results.join(
                    means[:1].select("model", "window"), on=["model", "window"]
                )
                .filter(pl.col("subject") == subject)
                .select("system", "subject", "model", "window", *RATES)
            )
    return pl.concat(rows)


def tuning_table(runs: dict[str, Path]) -> pl.DataFrame:
    """Best, median and worst validation score of every search."""
    rows = []
    for system, subjects in SUBJECTS.items():
        for subject in subjects:
            for model in MODELS[system]:
                for window in WINDOWS:
                    path = runs[system] / subject / f"{window}s" / model / "tuning.csv"
                    score = pl.col("validation_balanced_log_loss")
                    search = pl.read_csv(path).filter(score.is_finite())
                    search = search.sort("validation_balanced_log_loss")
                    losses = search["validation_balanced_log_loss"]
                    rows.append(
                        {
                            "system": system,
                            "subject": subject,
                            "model": model,
                            "window": window,
                            **search.drop("validation_balanced_log_loss").row(
                                0, named=True
                            ),
                            "best": losses[0],
                            "median": losses.median(),
                            "worst": losses[-1],
                        }
                    )
    return pl.DataFrame(rows)


def analyse(
    runs: dict[str, Path], selected: dict[str, tuple[str, int]]
) -> dict[str, pl.DataFrame]:
    """Every table of the report, keyed by file stem."""
    phases = load_phases()
    extended = pl.DataFrame(
        [
            dict(zip(RUN_KEY, (system, subject, model, window, seed), strict=True))
            | extended_run(
                with_phase(
                    load_windows(runs, system, subject, model, window, seed), phases
                )
            )
            for system, subjects in SUBJECTS.items()
            for subject in subjects
            for model in MODELS[system]
            for window in WINDOWS
            for seed in SEEDS
        ]
    )
    values = [name for name in extended.columns if name not in RUN_KEY]
    per_subject = extended.group_by(
        "system", "model", "window", "subject", maintain_order=True
    ).agg(pl.col(values).mean())
    combinations = per_subject.group_by(
        "system", "model", "window", maintain_order=True
    ).agg(pl.col(values).mean(), pl.col(values).std().name.suffix("_sd"))
    attempts = selected_attempts(runs, selected, phases)
    return {
        "runs_extended": extended,
        "per_subject_extended": per_subject,
        "combinations_extended": combinations,
        "selected_attempts": attempts,
        **error_tables(attempts),
        "matched_per_subject": matched_results(runs, selected),
        "nested_selection": nested_selection(per_subject),
        "tuning": tuning_table(runs),
    }


def main() -> None:
    """Write the tables of one pair of finished runs."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--csi", type=Path, required=True, help="CSI loso run")
    parser.add_argument("--camera", type=Path, required=True, help="camera run")
    parser.add_argument(
        "--selection", type=Path, required=True, help="aggregate.py's selection.json"
    )
    parser.add_argument("--output", type=Path, required=True, help="table directory")
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text())
    selected = {}
    for system in SUBJECTS:
        choice = selection[system]["selected"]
        if choice is None:
            raise SystemExit(f"{system}: the selection is tied")
        selected[system] = (choice["model"], choice["window"])
    args.output.mkdir(parents=True, exist_ok=True)
    tables = analyse({"csi": args.csi, "camera": args.camera}, selected)
    for name, table in tables.items():
        if name == "selected_attempts":
            table.write_parquet(args.output / f"{name}.parquet")
        else:
            table.write_csv(args.output / f"{name}.csv")
    (args.output / "selected.json").write_text(json.dumps(selected, indent=2) + "\n")
    print(f"Wrote {len(tables)} tables to {args.output}")


if __name__ == "__main__":
    main()
