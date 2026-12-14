"""Attempt decisions at threshold 0.5, aggregation order and model selection."""

import math

import polars as pl
import pytest

from fall_detection.analysis.attempt_metrics import (
    attempt_table,
    confusion_totals,
    evaluate_run,
    rates,
    scenario_totals,
    select_combination,
    summarize,
)


def windows(rows):
    return pl.DataFrame(
        [
            {
                "dataset": "s",
                "group": group,
                "segment_id": group,
                "activity_label": label,
                "start": start,
                "stop": start + 240,
                "target": int(label.endswith("_fall")),
                "probability": probability,
            }
            for group, label, start, probability in rows
        ]
    )


def test_an_attempt_scores_its_highest_window_at_a_fixed_threshold():
    predictions = windows(
        [
            ("s::a", "walk_to_fall", 0, 0.2),
            ("s::a", "walk_to_fall", 120, 0.5),
            ("s::b", "sit_to_stand", 0, 0.49),
            ("s::c", "stand", 0, 0.9),
        ]
    )
    table = attempt_table(predictions)
    assert table["group"].to_list() == ["s/a", "s/b", "s/c"]
    assert table["score"].to_list() == [0.5, 0.49, 0.9]
    assert table["predicted"].to_list() == [1, 0, 1]
    assert table["windows"].to_list() == [2, 1, 1]
    summary, _, errors = evaluate_run(predictions)
    assert (summary["tp"], summary["fp"], summary["tn"], summary["fn"]) == (1, 1, 1, 0)
    stand = errors.filter(pl.col("activity_label") == "stand").row(0, named=True)
    assert (stand["start_activity"], stand["end_activity"], stand["errors"]) == (
        "stand",
        "stand",
        1,
    )


def test_rates_are_nan_when_their_denominator_is_zero():
    values = rates({"tp": 0, "fp": 0, "tn": 5, "fn": 0})
    assert values["accuracy"] == 1.0 and values["specificity"] == 1.0
    assert math.isnan(values["precision"]) and math.isnan(values["recall"])
    assert math.isnan(values["f1"])
    summary, _, _ = evaluate_run(windows([("s::b", "sit_to_stand", 0, 0.1)]))
    assert summary["undefined"] == "precision,recall,f1"


def run(model, subject, seed, tp, fp, tn, fn):
    counts = {"tp": tp, "fp": fp, "tn": tn, "fn": fn}
    return {
        "system": "csi",
        "model": model,
        "window": 4,
        "subject": subject,
        "seed": seed,
        "attempts": tp + fp + tn + fn,
        **counts,
        **rates(counts),
    }


def test_aggregation_averages_seeds_within_subjects_before_subjects():
    runs = pl.DataFrame(
        [
            run("m", "a", 42, 4, 0, 4, 0),  # accuracy 1.0
            run("m", "a", 43, 2, 0, 4, 2),  # accuracy 0.75
            run("m", "b", 42, 1, 1, 1, 1),  # accuracy 0.5 (one seed)
        ]
    )
    summary = summarize(runs).row(0, named=True)
    # Subject means 0.875 and 0.5, not the pooled run mean 0.75.
    assert summary["accuracy_mean"] == pytest.approx(0.6875)
    assert summary["accuracy_sd"] == pytest.approx(pl.Series([0.875, 0.5]).std())
    totals = confusion_totals(runs).row(0, named=True)
    assert (totals["tp"], totals["fn"], totals["attempts"]) == (4.0, 2.0, 12.0)


def test_a_nan_rate_propagates_into_the_subject_mean():
    runs = pl.DataFrame([run("m", "a", 42, 0, 0, 4, 0), run("m", "a", 43, 2, 0, 2, 0)])
    assert math.isnan(summarize(runs)["precision_mean"][0])


def test_scenario_errors_are_seed_means_summed_over_subjects():
    rows = [
        {
            "system": "csi",
            "model": "m",
            "window": 4,
            "subject": subject,
            "seed": seed,
            "activity_label": "walk_to_fall",
            "start_activity": "walk",
            "end_activity": "fall",
            "target": 1,
            "attempts": 4,
            "errors": errors,
        }
        for subject, seed, errors in (("a", 42, 1), ("a", 43, 2), ("b", 42, 3))
    ]
    total = scenario_totals(pl.DataFrame(rows)).row(0, named=True)
    assert (total["attempts"], total["errors"]) == (8.0, 4.5)


def summary_row(model, window, accuracy, precision, recall):
    return {
        "system": "csi",
        "model": model,
        "window": window,
        "accuracy_mean": accuracy,
        "precision_mean": precision,
        "recall_mean": recall,
    }


def test_selection_counts_wins_and_breaks_a_tie_by_accuracy():
    clear = pl.DataFrame(
        [summary_row("a", 2, 0.9, 0.8, 0.7), summary_row("b", 2, 0.8, 0.9, 0.6)]
    )
    result = select_combination(clear)
    assert result["selected"] == {"system": "csi", "model": "a", "window": 2}
    tie = pl.DataFrame(
        [
            summary_row("a", 2, 0.9, 0.8, 0.7),
            summary_row("b", 2, 0.8, 0.9, 0.6),
            summary_row("c", 4, 0.7, 0.7, 0.8),
        ]
    )
    result = select_combination(tie)
    assert result["selected"] == {"system": "csi", "model": "a", "window": 2}
    assert len(result["tied"]) == 3
    assert result["tie_break"] == "accuracy"
    exact = pl.DataFrame(
        [summary_row("a", 2, 0.9, 0.8, 0.7), summary_row("b", 2, 0.9, 0.7, 0.8)]
    )
    result = select_combination(exact)
    assert result["selected"] is None
    assert len(result["tied"]) == 2
    nan = pl.DataFrame(
        [summary_row("a", 2, 0.9, math.nan, 0.7), summary_row("b", 2, 0.8, 0.5, 0.6)]
    )
    result = select_combination(nan)
    assert result["undefined"]["precision"] == [
        {"system": "csi", "model": "a", "window": 2}
    ]
    assert result["selected"] == {"system": "csi", "model": "a", "window": 2}
