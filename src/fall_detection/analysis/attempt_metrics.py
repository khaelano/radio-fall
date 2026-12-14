"""Attempt decisions at a fixed threshold, their metrics and their aggregation.

The thesis evaluates attempts (trials), not windows. An attempt's score is its
highest window probability (:func:`attempt_scores`) and the attempt is predicted as a fall when the score is at
least :data:`THRESHOLD`; no threshold is calibrated. An attempt's target is a
fall when any of its windows is, which matches its activity label in every
export (fall labels contain only fall windows).

Runs are aggregated per system, model and window length in a fixed order:
metrics are averaged over seeds within each held-out subject, then reported as
mean and sample standard deviation (``ddof=1``) across subjects. Confusion
cells and per-scenario errors are averaged over seeds within each subject and
then summed over subjects, so their total equals the number of test attempts.
A rate whose denominator is zero is NaN, propagates through the means, and is
reported; it is never replaced by a number.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import polars as pl

THRESHOLD = 0.5
"""Fixed decision threshold on window probabilities, offline and live."""

COUNTS = ("tp", "fp", "tn", "fn")
RATES = ("accuracy", "precision", "recall", "specificity", "f1")
SELECTION_METRICS = ("accuracy", "precision", "recall")
COMBINATION = ("system", "model", "window")
"""Columns that identify one evaluated combination."""

_WINDOW_COLUMNS = (
    "group",
    "segment_id",
    "start",
    "stop",
    "target",
    "probability",
    "activity_label",
)


def baseline_group(group: str) -> str:
    """Return an attempt identity as ``<session>/<attempt>``.

    Args:
        group: The sequence export's ``<session>::<attempt>`` identity, or one
            already in the returned form.

    Raises:
        ValueError: An identity without a session or attempt part.
    """
    session, separator, attempt = group.partition("::")
    if separator:
        if not session or not attempt:
            raise ValueError(f"Malformed sequence group: {group!r}")
        return f"{session}/{attempt}"
    if "/" not in group:
        raise ValueError(f"Group has no session part: {group!r}")
    return group


def attempt_scores(predictions: pl.DataFrame) -> pl.DataFrame:
    """Score each attempt by its highest window probability.

    Args:
        predictions: Windows with ``group``, ``target`` and ``probability``.

    Returns:
        One row per attempt (``<session>/<attempt>``) with its any-window
        ``target`` and ``score``, sorted by ``group``.
    """
    return (
        predictions.with_columns(
            pl.col("group").map_elements(baseline_group, return_dtype=pl.String)
        )
        .group_by("group")
        .agg(
            pl.col("target").max().cast(pl.Int64),
            pl.col("probability").max().cast(pl.Float64).alias("score"),
        )
        .sort("group")
    )


def attempt_table(
    predictions: pl.DataFrame, *, threshold: float = THRESHOLD
) -> pl.DataFrame:
    """Reduce window predictions to one decision per attempt.

    Args:
        predictions: Test windows with ``group``, ``segment_id``, ``start``,
            ``stop``, ``target``, ``probability`` and ``activity_label``, and
            optionally ``dataset``.
        threshold: Score at or above which an attempt is predicted as a fall.

    Returns:
        One row per attempt (baseline ``<session>/<attempt>`` identity) with
        ``target``, ``score``, ``predicted`` (0 or 1), ``activity_label``,
        ``windows`` and, when given, ``dataset``.

    Raises:
        ValueError: A required column is missing or an attempt has more than
            one activity label.
    """
    missing = set(_WINDOW_COLUMNS) - set(predictions.columns)
    if missing:
        raise ValueError(f"Predictions lack columns: {sorted(missing)}")
    scores = attempt_scores(predictions)
    extra = ["dataset"] if "dataset" in predictions.columns else []
    labels = (
        predictions.with_columns(
            pl.col("group").map_elements(baseline_group, return_dtype=pl.String)
        )
        .group_by("group")
        .agg(
            pl.col("activity_label").n_unique().alias("labels"),
            pl.col("activity_label").first(),
            pl.len().alias("windows"),
            *[pl.col(name).first() for name in extra],
        )
    )
    if labels["labels"].max() > 1:
        raise ValueError("An attempt has more than one activity label")
    return (
        scores.join(labels.drop("labels"), on="group", how="left")
        .with_columns((pl.col("score") >= threshold).cast(pl.Int64).alias("predicted"))
        .sort("group")
    )


def confusion_counts(attempts: pl.DataFrame) -> dict[str, int]:
    """Count true and false positives and negatives over attempts.

    Args:
        attempts: Rows with binary ``target`` and ``predicted``.

    Returns:
        ``tp``, ``fp``, ``tn`` and ``fn``.
    """
    target = attempts["target"].to_numpy()
    predicted = attempts["predicted"].to_numpy()
    return {
        "tp": int(((target == 1) & (predicted == 1)).sum()),
        "fp": int(((target == 0) & (predicted == 1)).sum()),
        "tn": int(((target == 0) & (predicted == 0)).sum()),
        "fn": int(((target == 1) & (predicted == 0)).sum()),
    }


def _ratio(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else math.nan


def rates(counts: Mapping[str, float]) -> dict[str, float]:
    """Accuracy, precision, recall, specificity and F1 of the fall class.

    F1 is ``2 TP / (2 TP + FP + FN)``, the harmonic mean of precision and
    recall where both exist. A rate whose denominator is zero is NaN.

    Args:
        counts: ``tp``, ``fp``, ``tn`` and ``fn`` (fractional values allowed).

    Returns:
        The five rates.
    """
    tp, fp, tn, fn = (counts[name] for name in COUNTS)
    return {
        "accuracy": _ratio(tp + tn, tp + fp + tn + fn),
        "precision": _ratio(tp, tp + fp),
        "recall": _ratio(tp, tp + fn),
        "specificity": _ratio(tn, tn + fp),
        "f1": _ratio(2 * tp, 2 * tp + fp + fn),
    }


def undefined_rates(values: Mapping[str, float]) -> list[str]:
    """Return the names of rates that are NaN, in :data:`RATES` order."""
    return [name for name in RATES if name in values and math.isnan(values[name])]


def activity_parts(label: str) -> tuple[str, str]:
    """Split ``<start>_to_<end>`` into its activities; other labels are both."""
    start, separator, end = label.partition("_to_")
    return (start, end) if separator else (label, label)


def scenario_errors(attempts: pl.DataFrame) -> pl.DataFrame:
    """Count attempts and misclassified attempts per activity label.

    Args:
        attempts: Output of :func:`attempt_table`.

    Returns:
        One row per ``activity_label`` with its ``start_activity`` and
        ``end_activity``, ``target``, ``attempts`` and ``errors`` (false
        negatives for falls, false positives for non-falls).
    """
    table = (
        attempts.group_by("activity_label")
        .agg(
            pl.col("target").first(),
            pl.len().alias("attempts"),
            (pl.col("target") != pl.col("predicted")).sum().alias("errors"),
        )
        .sort("activity_label")
    )
    parts = [activity_parts(label) for label in table["activity_label"]]
    return table.with_columns(
        pl.Series("start_activity", [start for start, _ in parts], pl.String),
        pl.Series("end_activity", [end for _, end in parts], pl.String),
    ).select(
        "activity_label",
        "start_activity",
        "end_activity",
        "target",
        "attempts",
        "errors",
    )


def evaluate_run(
    predictions: pl.DataFrame, *, threshold: float = THRESHOLD
) -> tuple[dict[str, Any], pl.DataFrame, pl.DataFrame]:
    """Score one trained model's test windows at attempt level.

    Args:
        predictions: Test windows as for :func:`attempt_table`.
        threshold: Decision threshold.

    Returns:
        A summary (attempts, the four counts, the five rates and
        ``undefined``, a comma-separated list of NaN rates), the attempt table
        and the per-scenario errors.
    """
    attempts = attempt_table(predictions, threshold=threshold)
    counts = confusion_counts(attempts)
    values = rates(counts)
    summary = {
        "attempts": attempts.height,
        **counts,
        **values,
        "undefined": ",".join(undefined_rates(values)),
    }
    return summary, attempts, scenario_errors(attempts)


def per_subject(runs: pl.DataFrame, by: Sequence[str] = COMBINATION) -> pl.DataFrame:
    """Average counts and rates over seeds within each subject.

    Args:
        runs: One row per run with the ``by`` columns, ``subject``, ``seed``,
            the counts and the rates.
        by: Columns that identify a combination.

    Returns:
        One row per combination and subject with ``seeds`` and, per rate, the
        number of seeds where it was undefined (``<rate>_undefined_seeds``).
        A NaN rate in any seed makes that subject's mean NaN.
    """
    return (
        runs.group_by([*by, "subject"])
        .agg(
            pl.len().alias("seeds"),
            *[pl.col(name).cast(pl.Float64).mean() for name in COUNTS],
            *[pl.col(name).mean() for name in RATES],
            *[
                pl.col(name).is_nan().sum().alias(f"{name}_undefined_seeds")
                for name in RATES
            ],
        )
        .sort([*by, "subject"])
    )


def summarize(runs: pl.DataFrame, by: Sequence[str] = COMBINATION) -> pl.DataFrame:
    """Mean and sample standard deviation of each rate across subjects.

    Args:
        runs: As for :func:`per_subject`.
        by: Columns that identify a combination.

    Returns:
        One row per combination with ``subjects``, ``seeds`` (the smallest
        per-subject seed count) and ``<rate>_mean`` and ``<rate>_sd``. The SD
        uses ``ddof=1`` and is null with one subject.
    """
    return (
        per_subject(runs, by)
        .group_by(list(by))
        .agg(
            pl.len().alias("subjects"),
            pl.col("seeds").min(),
            *[pl.col(name).mean().alias(f"{name}_mean") for name in RATES],
            *[pl.col(name).std(ddof=1).alias(f"{name}_sd") for name in RATES],
        )
        .sort(list(by))
    )


def confusion_totals(
    runs: pl.DataFrame, by: Sequence[str] = COMBINATION
) -> pl.DataFrame:
    """Seed-averaged confusion cells summed over subjects.

    Args:
        runs: As for :func:`per_subject`.
        by: Columns that identify a combination.

    Returns:
        One row per combination with fractional ``tp``, ``fp``, ``tn``, ``fn``
        and their total ``attempts``.
    """
    return (
        per_subject(runs, by)
        .group_by(list(by))
        .agg(pl.len().alias("subjects"), *[pl.col(name).sum() for name in COUNTS])
        .with_columns(pl.sum_horizontal(*COUNTS).alias("attempts"))
        .sort(list(by))
    )


def scenario_totals(
    scenarios: pl.DataFrame, by: Sequence[str] = COMBINATION
) -> pl.DataFrame:
    """Seed-averaged per-scenario errors summed over subjects.

    Args:
        scenarios: One row per run and activity label with the ``by``
            columns, ``subject``, ``seed`` and the columns of
            :func:`scenario_errors`.
        by: Columns that identify a combination.

    Returns:
        One row per combination and activity label with ``attempts``,
        fractional ``errors`` and ``error_rate``.
    """
    labels = ["activity_label", "start_activity", "end_activity", "target"]
    return (
        scenarios.group_by([*by, "subject", *labels])
        .agg(
            pl.col("attempts").cast(pl.Float64).mean(),
            pl.col("errors").cast(pl.Float64).mean(),
        )
        .group_by([*by, *labels])
        .agg(pl.col("attempts").sum(), pl.col("errors").sum())
        .with_columns((pl.col("errors") / pl.col("attempts")).alias("error_rate"))
        .sort([*by, "target", "activity_label"])
    )


def select_combination(
    summary: pl.DataFrame,
    *,
    by: Sequence[str] = COMBINATION,
    metrics: Sequence[str] = SELECTION_METRICS,
    tie_break: str = "accuracy",
) -> dict[str, Any]:
    """Choose the combination with the most wins over the selection metrics.

    Each metric's highest mean gives one vote; every combination tied at that
    value receives it. A combination whose mean is NaN cannot win that metric
    and is listed under ``undefined``. The combination with the most votes is
    selected. When several share the most votes, the one with the highest
    ``tie_break`` mean is selected; if that is tied too (or NaN for all of
    them), none is selected.

    Args:
        summary: Output of :func:`summarize`, restricted to one system.
        by: Columns that identify a combination.
        metrics: Rates that vote.
        tie_break: Rate that decides between combinations with the most votes.

    Returns:
        ``votes`` (metric to winning combinations), ``wins`` (one entry per
        combination), ``undefined`` (metric to combinations with a NaN mean),
        ``selected`` (a combination or None), ``tied`` (the combinations that
        shared the most votes, empty without a tie) and ``tie_break`` (the
        rate that decided it, or None).
    """
    rows = summary.to_dicts()
    keys = [tuple(row[name] for name in by) for row in rows]
    wins = dict.fromkeys(keys, 0)
    votes, undefined = {}, {}
    for metric in metrics:
        values = {
            key: row[f"{metric}_mean"] for key, row in zip(keys, rows, strict=True)
        }
        finite = {key: value for key, value in values.items() if value is not None}
        finite = {key: value for key, value in finite.items() if math.isfinite(value)}
        undefined[metric] = [
            dict(zip(by, key, strict=True)) for key in values if key not in finite
        ]
        if not finite:
            votes[metric] = []
            continue
        best = max(finite.values())
        winners = [key for key, value in finite.items() if abs(value - best) <= 1e-12]
        votes[metric] = [dict(zip(by, key, strict=True)) for key in winners]
        for key in winners:
            wins[key] += 1
    most = max(wins.values()) if wins else 0
    leaders = [key for key, count in wins.items() if count == most]
    chosen = leaders
    if len(leaders) > 1:
        by_key = dict(zip(keys, rows, strict=True))
        scores = {key: by_key[key][f"{tie_break}_mean"] for key in leaders}
        scores = {
            key: value
            for key, value in scores.items()
            if value is not None and math.isfinite(value)
        }
        if scores:
            best = max(scores.values())
            chosen = [
                key for key, value in scores.items() if abs(value - best) <= 1e-12
            ]
    return {
        "votes": votes,
        "wins": [
            {**dict(zip(by, key, strict=True)), "wins": count}
            for key, count in wins.items()
        ],
        "undefined": undefined,
        "selected": dict(zip(by, chosen[0], strict=True)) if len(chosen) == 1 else None,
        "tied": [dict(zip(by, key, strict=True)) for key in leaders]
        if len(leaders) > 1
        else [],
        "tie_break": tie_break if len(leaders) > 1 and len(chosen) == 1 else None,
    }
