"""Draw the evaluation report's figures from ``report_analysis.py``'s tables.

Run from the repository root::

    uv run --no-sync python tools/thesis/report_figures.py <tables> <output>
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import polars as pl
from matplotlib.colors import LinearSegmentedColormap

SUBJECTS = ("akmal", "khaelano", "rafly", "arifki")
ACTIVITIES = (
    "sit_to_stand",
    "sit_to_walk",
    "stand_to_sit",
    "stand_to_walk",
    "walk_to_sit",
    "walk_to_stand",
    "stand",
    "sit_to_fall",
    "stand_to_fall",
    "walk_to_fall",
)
NON_FALLS = 7  # the first rows of ACTIVITIES
COLORS = {"csi": "#2370cd", "camera": "#d9730d"}
NAMES = {"csi": "CSI", "camera": "Camera"}
INK, SECONDARY, GRID, AXIS = "#0b0b0b", "#52514e", "#e1e0d9", "#c3c2b7"
ERROR_COLORS = LinearSegmentedColormap.from_list(
    "errors", ["#f9f9f7", "#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]
)
STYLE = {
    "font.size": 8.5,
    "axes.titlesize": 9,
    "axes.titlelocation": "left",
    "axes.labelcolor": SECONDARY,
    "axes.edgecolor": AXIS,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "xtick.color": SECONDARY,
    "ytick.color": SECONDARY,
    "legend.frameon": False,
    "savefig.dpi": 200,
}


def accuracy_per_subject(
    runs: pl.DataFrame, selected: dict[str, tuple[str, int]]
) -> plt.Figure:
    """Seeds and mean of the selected models for every held-out subject."""
    fig, ax = plt.subplots(figsize=(6.6, 2.9), layout="constrained")
    handles = []
    for shift, system in ((0.14, "csi"), (-0.14, "camera")):
        model, window = selected[system]
        part = runs.filter(pl.col("model") == model, pl.col("window") == window)
        for row, subject in enumerate(reversed(SUBJECTS)):
            values = part.filter(pl.col("subject") == subject)["accuracy"].to_numpy()
            y = row + shift
            if not len(values):
                ax.text(0.655, y, "no video", color=SECONDARY, va="center", fontsize=8)
                continue
            color, mean = COLORS[system], values.mean()
            ax.plot(values, np.full(len(values), y), "o", ms=4.5, c=color, alpha=0.35)
            (dot,) = ax.plot(
                mean, y, "o", ms=9, c=color, mec="white", mew=1.5, ls="none"
            )
            ax.annotate(
                f"{mean:.3f}",
                (mean, y),
                (0, 8),
                textcoords="offset points",
                ha="center",
                fontsize=7.5,
                color=INK,
            )
        dot.set_label(f"{NAMES[system]}, {model} {window} s")
        handles.append(dot)
    ax.set(
        yticks=range(len(SUBJECTS)),
        yticklabels=SUBJECTS[::-1],
        xlim=(0.65, 1.02),
        ylim=(-0.5, 3.6),
        xlabel="Attempt accuracy (small dots: five seeds, large dot: mean)",
    )
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    fig.legend(handles=handles, loc="outside upper left", ncols=2)
    return fig


def window_length(
    runs: pl.DataFrame, selected: dict[str, tuple[str, int]]
) -> plt.Figure:
    """Accuracy of the selected families against window length, per subject."""
    fig, axes = plt.subplots(
        1, 2, figsize=(6.6, 2.7), sharey=True, layout="constrained"
    )
    for ax, (system, (model, _)) in zip(axes, selected.items(), strict=True):
        means = (
            runs.filter(pl.col("model") == model)
            .group_by("subject", "window")
            .agg(pl.col("accuracy").mean())
            .sort("window")
        )
        ends = []
        for (subject,), line in means.group_by("subject", maintain_order=True):
            ax.plot(
                line["window"],
                line["accuracy"],
                "-o",
                color=COLORS[system],
                lw=2,
                ms=5,
                mec="white",
                alpha=0.8,
            )
            ends.append((line["accuracy"][-1] - 0.015, subject))
        height = 0.0
        for end, subject in sorted(ends):  # keep neighbouring names apart
            height = max(end, height + 0.034)
            ax.text(6.18, height, subject, va="center", fontsize=8, color=INK)
        ax.set(
            title=f"{NAMES[system]}, {model}",
            xlabel="Window length (s)",
            xticks=(2, 4, 6),
            xlim=(1.8, 7.3),
            ylim=(0.5, 1.05),
        )
        ax.grid(axis="y", color=GRID, lw=0.6)
    axes[0].set_ylabel("Attempt accuracy")
    return fig


def errors_activity_subject(
    errors: pl.DataFrame, selected: dict[str, tuple[str, int]]
) -> plt.Figure:
    """Error rate of the selected models per activity and held-out subject."""
    fig, axes = plt.subplots(
        1, 2, figsize=(6.8, 4), sharey=True, layout="constrained", width_ratios=(4, 3)
    )
    for ax, (system, (model, window)) in zip(axes, selected.items(), strict=True):
        part = errors.filter(pl.col("system") == system)
        subjects = [s for s in SUBJECTS if part[s].null_count() < part.height]
        rates = (
            pl.DataFrame({"activity_label": ACTIVITIES})
            .join(part, on="activity_label", how="left", maintain_order="left")
            .select(pl.col(subjects).cast(pl.Float64))
            .to_numpy()
        )
        image = ax.pcolormesh(
            np.ma.masked_invalid(rates),
            cmap=ERROR_COLORS,
            vmin=0,
            vmax=1,
            edgecolors="white",
            linewidth=2,
        )
        for (row, column), rate in np.ndenumerate(rates):
            ax.text(
                column + 0.5,
                row + 0.5,
                "–" if np.isnan(rate) else f"{rate:.0%}",
                ha="center",
                va="center",
                fontsize=8,
                color="white" if rate > 0.45 else INK,
            )
        ax.axhline(NON_FALLS, color=SECONDARY, lw=1)
        ax.set(
            title=f"{NAMES[system]}, {model} {window} s",
            xticks=np.arange(len(subjects)) + 0.5,
            xticklabels=subjects,
        )
        ax.tick_params(length=0)
        ax.spines[:].set_visible(False)
    axes[0].set(yticks=np.arange(len(ACTIVITIES)) + 0.5, yticklabels=ACTIVITIES)
    axes[0].invert_yaxis()
    fig.colorbar(
        image,
        ax=axes,
        label="Misclassified attempts",
        shrink=0.6,
        format=lambda value, _: f"{value:.0%}",
    )
    return fig


def main() -> None:
    """Write the three figures as PNG."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tables", type=Path, help="report_analysis.py's output")
    parser.add_argument("output", type=Path, help="figure directory")
    args = parser.parse_args()
    plt.rcParams.update(STYLE)
    runs = pl.read_csv(args.tables / "runs_extended.csv")
    errors = pl.read_csv(args.tables / "errors_activity_subject.csv")
    selected = json.loads((args.tables / "selected.json").read_text())
    args.output.mkdir(parents=True, exist_ok=True)
    for name, fig in {
        "accuracy-per-subject": accuracy_per_subject(runs, selected),
        "window-length": window_length(runs, selected),
        "errors-activity-subject": errors_activity_subject(errors, selected),
    }.items():
        fig.savefig(args.output / f"{name}.png")
        plt.close(fig)
    print("Wrote the figures to", args.output)


if __name__ == "__main__":
    main()
