"""Analyse a live test: both systems' trial decisions, CSI latency and delivery.

Reads the run directories of ``csi-live`` and the camera detector, each with
the cue tool's ``trials.jsonl`` and its ``predictions.jsonl``, and writes:

- ``trials.csv``: every accepted trial with both systems' decision, score and
  window counts side by side;
- ``metrics.csv`` and ``figures/confusion-live-<system>.png``: counts and
  rates per system over the accepted trials (single values, no SD);
- ``latency.csv`` and ``latency.json``: CSI detection latency
  ``T_deteksi - T_awal`` of correctly detected falls (mean, min, max), from
  the onset annotation CSV (format in docs/thesis-evaluation.md);
- ``network_trials.csv`` and ``network_session.csv``: per receiver,
  reception rate ``f = N_received / t`` and loss ratio
  ``r = (N_sent - N_received) / N_sent`` from the CSI run's gateway journals.

Run from the repository root, with no options after a live test::

    uv run --no-sync python tools/thesis/live_analysis.py

It analyses the newest CSI run that holds cue-tool markers, the camera run
with the same markers, and the onset annotation ``onsets.csv`` in the CSI run
directory when it exists (without it, latency is skipped). ``--csi-run``,
``--camera-run`` and ``--onsets`` choose other ones.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import polars as pl
from aggregate import confusion_figure

from fall_detection.analysis.live_test import (
    MARKERS,
    PREDICTIONS,
    UNKNOWN_POLICIES,
    WINDOW_RULES,
    assign_windows,
    clock_offset_ns,
    decide_trials,
    delivery,
    final_attempts,
    journal_samples,
    latencies,
    read_onsets,
    read_predictions,
    read_trials,
    session_delivery,
    trial_metrics,
)

DETECTOR_RUNS = ROOT / "data/experiments/detector"
CAMERA_RUNS = ROOT / "data/experiments/camera"


def newest_session(folder: Path, pattern: str) -> Path | None:
    """Newest run directory matching ``pattern`` that holds cue-tool markers."""
    runs = sorted(path for path in folder.glob(pattern) if (path / MARKERS).is_file())
    return runs[-1] if runs else None


def matching_camera_run(trials: pl.DataFrame) -> Path | None:
    """Newest camera run whose markers are the CSI run's markers."""
    for run in sorted(CAMERA_RUNS.glob("camera-20*"), reverse=True):
        if (run / MARKERS).is_file() and read_trials(run / MARKERS).equals(trials):
            return run
    return None


def system_trials(
    run: Path, model: str | None, trials: pl.DataFrame, args
) -> pl.DataFrame:
    """Decide every attempt of one system and keep the accepted ones."""
    predictions = read_predictions(run / PREDICTIONS, model)
    windows = assign_windows(predictions, trials, rule=args.rule)
    decided = decide_trials(windows, trials, unknown=args.unknown)
    return final_attempts(decided)


def main() -> None:
    """Analyse one live session."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--csi-run", type=Path, help="default: the newest CSI run with markers"
    )
    parser.add_argument(
        "--camera-run", type=Path, help="default: the camera run with the same markers"
    )
    parser.add_argument(
        "--no-camera", action="store_true", help="analyse the CSI detector only"
    )
    parser.add_argument("--csi-model", help="model ID in the CSI log (if several)")
    parser.add_argument(
        "--onsets", type=Path, help="fall onset CSV (default: <csi run>/onsets.csv)"
    )
    parser.add_argument("--unknown", choices=UNKNOWN_POLICIES, default="ignore")
    parser.add_argument("--rule", choices=WINDOW_RULES, default="centre")
    parser.add_argument("--output", type=Path, help="default: <csi run>/live-analysis")
    parser.add_argument(
        "--journal",
        type=Path,
        help="directory with transport/gateway/<run>/ (default: the CSI run; "
        "a replay run has none, so pass its capture)",
    )
    parser.add_argument(
        "--no-network", action="store_true", help="skip the journal delivery metrics"
    )
    args = parser.parse_args()
    if args.csi_run is None:
        args.csi_run = newest_session(DETECTOR_RUNS, "native-20*")
        if args.csi_run is None:
            parser.error(
                f"no CSI run with {MARKERS} in {DETECTOR_RUNS}; run the live test first"
            )
    trials = read_trials(args.csi_run / MARKERS)
    if args.no_camera:
        args.camera_run = None
    elif args.camera_run is None:
        args.camera_run = matching_camera_run(trials)
        if args.camera_run is None:
            parser.error(
                f"no camera run in {CAMERA_RUNS} has the markers of {args.csi_run}; "
                "pass --camera-run, or --no-camera for CSI only"
            )
    if args.onsets is None and (args.csi_run / "onsets.csv").is_file():
        args.onsets = args.csi_run / "onsets.csv"
    print("CSI run:   ", args.csi_run)
    print("Camera run:", args.camera_run or "none")
    print("Onsets:    ", args.onsets or f"none (put onsets.csv in {args.csi_run})")
    output = args.output or args.csi_run / "live-analysis"
    (output / "figures").mkdir(parents=True, exist_ok=True)

    if args.camera_run is not None:
        camera_markers = read_trials(args.camera_run / MARKERS)
        if not camera_markers.equals(trials):
            raise SystemExit("The two runs' trials.jsonl differ; check the runs")
    systems = {"csi": (args.csi_run, args.csi_model)}
    if args.camera_run is not None:
        systems["camera"] = (args.camera_run, None)

    decided, metric_rows = {}, []
    for name, (run, model) in systems.items():
        frame = system_trials(run, model, trials, args)
        decided[name] = frame
        values = trial_metrics(frame)
        metric_rows.append({"system": name, **values})
        model_id = read_predictions(run / PREDICTIONS, model)["model_id"][0]
        valid = values["trials"] - values["invalid"]
        confusion_figure(
            {k: values[k] for k in ("tp", "fp", "tn", "fn")},
            output / "figures" / f"confusion-live-{name}.png",
            title=f"Live test, {name.upper()} {model_id}\n{valid} valid trials",
        )
    metrics = pl.DataFrame(metric_rows)
    metrics.write_csv(output / "metrics.csv")
    print(metrics)

    keys = ["trial", "attempt", "scenario_id", "activity_label", "target"]
    table = None
    for name, frame in decided.items():
        part = frame.select(
            *keys,
            *[
                pl.col(column).alias(f"{name}_{column}")
                for column in (
                    "score",
                    "predicted",
                    "valid",
                    "windows",
                    "usable_windows",
                    "unknown_windows",
                )
            ],
        )
        table = (
            part
            if table is None
            else table.join(part, on=keys, how="full", coalesce=True)
        )
    table = table.sort("trial")
    if "camera" in decided:
        table = table.with_columns(
            (pl.col("csi_predicted") == pl.col("target")).alias("csi_correct"),
            (pl.col("camera_predicted") == pl.col("target")).alias("camera_correct"),
        )
    table.write_csv(output / "trials.csv")
    invalid = {name: int((~frame["valid"]).sum()) for name, frame in decided.items()}
    if any(invalid.values()):
        print("Accepted trials without a usable window (left out of metrics):", invalid)

    latency_summary: dict = {"detected_falls": 0}
    if args.onsets is not None:
        frames = None
        if (
            args.camera_run is not None
            and (args.camera_run / "video_frames.csv").is_file()
        ):
            frames = pl.read_csv(args.camera_run / "video_frames.csv")
        onsets = read_onsets(
            args.onsets, frames, clock_offset_ns(args.csi_run / MARKERS)
        )
        late = latencies(decided["csi"], onsets)
        late.write_csv(output / "latency.csv")
        known = late.filter(pl.col("latency_s").is_not_null())
        latency_summary = {
            "detected_falls": late.height,
            "annotated": known.height,
            "missing_annotation": late.filter(pl.col("latency_s").is_null())[
                "trial"
            ].to_list(),
            "mean_s": known["latency_s"].mean() if known.height else math.nan,
            "min_s": known["latency_s"].min() if known.height else math.nan,
            "max_s": known["latency_s"].max() if known.height else math.nan,
            "clock": "host CLOCK_MONOTONIC (detector publication and video frames)",
        }
        print("CSI latency:", latency_summary)
    (output / "latency.json").write_text(json.dumps(latency_summary, indent=2) + "\n")

    if not args.no_network:
        samples = journal_samples(args.journal or args.csi_run)
        intervals = (
            decided["csi"]
            .select("trial", "attempt", "activity_label", "start_ns", "end_ns")
            .to_dicts()
        )
        delivery(samples, intervals).write_csv(output / "network_trials.csv")
        session = session_delivery(samples)
        session.write_csv(output / "network_session.csv")
        print(session)
    (output / "settings.json").write_text(
        json.dumps(
            {
                "csi_run": str(args.csi_run),
                "camera_run": None if args.camera_run is None else str(args.camera_run),
                "unknown": args.unknown,
                "rule": args.rule,
                "threshold": 0.5,
                "onsets": None if args.onsets is None else str(args.onsets),
            },
            indent=2,
        )
        + "\n"
    )
    print("Written to", output)


if __name__ == "__main__":
    main()
