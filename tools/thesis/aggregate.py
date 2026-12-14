"""Aggregate the leave-one-subject-out runs of both systems and select a model.

Reads the window predictions of a CSI run (``tools/thesis/csi_evaluation.py
loso``) and of a camera run (``04_camera_pose``), recomputes every run's
attempt metrics at threshold 0.5 (``fall_detection.analysis.attempt_metrics``),
checks them against the runs' own ``runs.csv`` and writes, per system, model
and window length:

- ``summary.csv``: rates as mean and sample SD (ddof=1) across subjects of the
  per-subject seed means;
- ``per_subject.csv``: the seed means per subject;
- ``confusion.csv``: seed-averaged cells summed over subjects;
- ``scenario_errors.csv``: misclassified attempts per activity label, in the
  same order;
- ``undefined_rates.csv``: every run with a NaN rate (zero denominator);
- ``attempt_counts.csv`` and ``missing_attempts.csv`` from the runs;
- ``selection.json``: wins on accuracy, precision and recall per system;
- ``figures/confusion-<system>-<model>-<window>s.png``.

When combinations share the most wins, the highest mean accuracy among them
is selected. Only if that ties too are the tied combinations printed and the
script exits with status 3 without choosing.

Run from the repository root::

    uv run --no-sync python tools/thesis/aggregate.py \
        --csi artifacts/notebooks/thesis_csi/<run> \
        --camera artifacts/notebooks/04_camera_pose/<run>
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import polars as pl
from matplotlib.colors import LinearSegmentedColormap

from fall_detection.analysis.attempt_metrics import (
    COMBINATION,
    COUNTS,
    RATES,
    confusion_totals,
    evaluate_run,
    per_subject,
    scenario_totals,
    select_combination,
    summarize,
)

# Single-hue sequential ramp (light to dark blue) for cell shares.
CELL_COLORS = LinearSegmentedColormap.from_list(
    "share", ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
)
TEXT = "#1f1f1f"
SURFACE = "#ffffff"


def prediction_files(run: Path, system: str) -> list[tuple[dict, Path]]:
    """Locate one test-prediction file per run in either system's layout."""
    found = []
    if system == "csi":
        pattern = "*/*s/*/seed-*/*-test-predictions.parquet"
    else:
        pattern = "*/*s/*/seed-*-test-predictions.parquet"
    for path in sorted(run.glob(pattern)):
        relative = path.relative_to(run).parts
        subject, window, model = relative[0], int(relative[1][:-1]), relative[2]
        seed_part = relative[3] if system == "csi" else path.name
        seed = int(seed_part.split("-")[1])
        found.append(
            (
                {
                    "system": system,
                    "model": model,
                    "window": window,
                    "subject": subject,
                    "seed": seed,
                },
                path,
            )
        )
    if not found:
        raise SystemExit(f"No test predictions under {run}")
    return found


def recompute(run: Path, system: str) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Attempt metrics and per-scenario errors of every run, from predictions."""
    rows, scenarios = [], []
    for key, path in prediction_files(run, system):
        summary, _, errors = evaluate_run(pl.read_parquet(path))
        rows.append({**key, **summary})
        scenarios += [{**key, **row} for row in errors.to_dicts()]
    runs = pl.DataFrame(rows)
    recorded = run / "runs.csv"
    if recorded.is_file():
        keys = ["system", "model", "window", "subject", "seed"]
        stored = pl.read_csv(recorded).select(*keys, *COUNTS)
        joined = runs.select(*keys, *COUNTS).join(
            stored, on=keys, how="full", suffix="_recorded", coalesce=True
        )
        differs = joined.filter(
            pl.any_horizontal(
                [pl.col(name).ne_missing(pl.col(f"{name}_recorded")) for name in COUNTS]
            )
        )
        if differs.height:
            print(f"WARNING: {run} runs.csv differs from its predictions:")
            print(differs)
    return runs, pl.DataFrame(scenarios)


def read_counts(run: Path, system: str, name: str) -> pl.DataFrame | None:
    """A run's attempt-count table with its system, if present."""
    path = run / name
    if not path.is_file():
        return None
    frame = pl.read_csv(path, infer_schema_length=0)
    return frame.with_columns(pl.lit(system).alias("system"))


def confusion_figure(row: dict, output: Path, title: str | None = None) -> None:
    """Draw one combination's summed confusion matrix with fractional cells."""
    cells = np.array([[row["tp"], row["fn"]], [row["fp"], row["tn"]]], dtype=float)
    totals = cells.sum(axis=1, keepdims=True)
    shares = np.divide(cells, totals, out=np.zeros_like(cells), where=totals > 0)
    figure, axis = plt.subplots(figsize=(4.2, 3.6), constrained_layout=True)
    figure.patch.set_facecolor(SURFACE)
    axis.imshow(shares, cmap=CELL_COLORS, vmin=0, vmax=1)
    for i in range(2):
        for j in range(2):
            ink = SURFACE if shares[i, j] > 0.55 else TEXT
            axis.text(
                j,
                i,
                f"{cells[i, j]:.1f}\n({shares[i, j]:.0%} of row)",
                ha="center",
                va="center",
                color=ink,
                fontsize=10,
            )
    axis.set_xticks([0, 1], ["Fall", "Non-fall"])
    axis.set_yticks([0, 1], ["Fall", "Non-fall"])
    axis.set_xlabel("Predicted (score ≥ 0.5)", color=TEXT)
    axis.set_ylabel("Actual", color=TEXT)
    axis.tick_params(length=0, colors=TEXT)
    for spine in axis.spines.values():
        spine.set_visible(False)
    # A 2 px surface gap between the cells.
    for position in (0.5,):
        axis.axhline(position, color=SURFACE, linewidth=2)
        axis.axvline(position, color=SURFACE, linewidth=2)
    axis.set_title(
        title
        or f"{row['system'].upper()} {row['model']} {row['window']} s\n"
        f"{row['attempts']:.0f} attempts, {row['subjects']} "
        f"subject{'s' if row['subjects'] != 1 else ''} "
        "(seed means summed)",
        color=TEXT,
        fontsize=10,
    )
    figure.savefig(output, dpi=200, facecolor=SURFACE)
    plt.close(figure)


def formatted(summary: pl.DataFrame) -> pl.DataFrame:
    """Add ``<rate>`` columns as ``mean ± SD`` text for tables."""

    def text(mean: float | None, sd: float | None) -> str:
        if mean is None or math.isnan(mean):
            return "NaN"
        if sd is None or math.isnan(sd):
            return f"{mean:.3f}"
        return f"{mean:.3f} ± {sd:.3f}"

    return summary.with_columns(
        pl.struct(f"{name}_mean", f"{name}_sd")
        .map_elements(
            lambda v, name=name: text(v[f"{name}_mean"], v[f"{name}_sd"]),
            return_dtype=pl.String,
        )
        .alias(name)
        for name in RATES
    )


def main() -> None:
    """Aggregate the given runs and write tables, figures and the selection."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--csi", type=Path, help="CSI loso run directory")
    parser.add_argument("--camera", type=Path, help="04_camera_pose run directory")
    parser.add_argument(
        "--output",
        type=Path,
        help="output directory (default: <first run>/aggregate)",
    )
    args = parser.parse_args()
    runs_by_system = {
        system: path
        for system, path in (("csi", args.csi), ("camera", args.camera))
        if path is not None
    }
    if not runs_by_system:
        parser.error("give --csi, --camera or both")
    output = args.output or next(iter(runs_by_system.values())) / "aggregate"
    (output / "figures").mkdir(parents=True, exist_ok=True)

    all_runs, all_scenarios, counts, missing = [], [], [], []
    for system, run in runs_by_system.items():
        runs, scenarios = recompute(run.resolve(), system)
        all_runs.append(runs)
        all_scenarios.append(scenarios)
        for name, bucket in (
            ("attempt_counts.csv", counts),
            ("missing_attempts.csv", missing),
        ):
            frame = read_counts(run, system, name)
            if frame is not None:
                bucket.append(frame)
    runs = pl.concat(all_runs, how="diagonal_relaxed")
    scenarios = pl.concat(all_scenarios, how="diagonal_relaxed")
    expected = len(runs_by_system)
    print("Runs per combination (subjects x seeds):")
    print(
        runs.group_by(COMBINATION)
        .agg(pl.col("subject").n_unique().alias("subjects"), pl.len().alias("runs"))
        .sort(COMBINATION)
    )

    summary = summarize(runs)
    formatted(summary).write_csv(output / "summary.csv")
    per_subject(runs).write_csv(output / "per_subject.csv")
    confusion = confusion_totals(runs)
    tested = runs.group_by([*COMBINATION, "subject"]).agg(pl.col("attempts").first())
    tested = tested.group_by(COMBINATION).agg(pl.col("attempts").sum().alias("tested"))
    confusion = confusion.join(tested, on=list(COMBINATION)).sort(COMBINATION)
    mismatch = confusion.filter((pl.col("attempts") - pl.col("tested")).abs() > 1e-9)
    if mismatch.height:
        raise SystemExit(f"Confusion totals differ from tested attempts:\n{mismatch}")
    confusion.drop("tested").write_csv(output / "confusion.csv")
    scenario_totals(scenarios).write_csv(output / "scenario_errors.csv")
    undefined = runs.filter(pl.col("undefined") != "").select(
        *COMBINATION, "subject", "seed", "undefined", *COUNTS
    )
    undefined.write_csv(output / "undefined_rates.csv")
    if counts:
        pl.concat(counts, how="diagonal_relaxed").write_csv(
            output / "attempt_counts.csv"
        )
    if missing:
        pl.concat(missing, how="diagonal_relaxed").write_csv(
            output / "missing_attempts.csv"
        )
    for row in confusion.to_dicts():
        confusion_figure(
            row,
            output
            / "figures"
            / f"confusion-{row['system']}-{row['model']}-{row['window']}s.png",
        )

    selection, tied = {}, False
    for system in runs_by_system:
        result = select_combination(summary.filter(pl.col("system") == system))
        selection[system] = result
        print(f"\n{system}: wins", result["wins"])
        for metric, combos in result["undefined"].items():
            if combos:
                print(f"  {metric} undefined (NaN mean) for {combos}")
        if result["selected"] is not None:
            if result["tie_break"]:
                print(f"  tied on wins: {result['tied']}; broken by accuracy")
            print(f"  selected: {result['selected']}")
        else:
            tied = True
            print(f"  TIE, no selection; decide among: {result['tied']}")
    (output / "selection.json").write_text(json.dumps(selection, indent=2) + "\n")
    if undefined.height:
        print(
            f"\n{undefined.height} runs have undefined rates; see undefined_rates.csv"
        )
    print("\nWritten to", output, f"({expected} system(s))")
    if tied:
        sys.exit(3)


if __name__ == "__main__":
    main()
