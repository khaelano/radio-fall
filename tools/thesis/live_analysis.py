"""Analyse a live test: the CSI trial decisions, latency and delivery.

Reads a session folder of ``tools/thesis/live_test.py``
(``data/experiments/live-test/<time>/``): its ``session.json`` names the CSI
run directory, which holds ``trials.jsonl`` and ``predictions.jsonl``. Writes
to ``<session>/live-analysis/``:

- ``trials.csv``: every accepted trial with its decision, score and window
  counts;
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

It analyses the newest session, with the onset annotation ``onsets.csv`` in
the session folder when it exists (without it, latency is skipped); onset
frames refer to the session's ``video.avi``. ``--session`` picks another
session. Runs made without the console (``csi-live`` and ``cue_trials.py``)
are analysed with ``--csi-run`` and optionally ``--camera-run``.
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

SESSIONS = ROOT / "data/experiments/live-test"


def newest_session() -> Path | None:
    """Newest live-test session folder that holds a ``session.json``."""
    folders = sorted(path.parent for path in SESSIONS.glob("*/session.json"))
    return folders[-1] if folders else None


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
        "--session", type=Path, help="live-test session folder (default: newest)"
    )
    parser.add_argument(
        "--csi-run", type=Path, help="a CSI run without a session (instead of one)"
    )
    parser.add_argument(
        "--camera-run", type=Path, help="with --csi-run: a camera detector run"
    )
    parser.add_argument("--csi-model", help="model ID in the CSI log (if several)")
    parser.add_argument(
        "--onsets", type=Path, help="fall onset CSV (default: <session>/onsets.csv)"
    )
    parser.add_argument("--unknown", choices=UNKNOWN_POLICIES, default="ignore")
    parser.add_argument("--rule", choices=WINDOW_RULES, default="centre")
    parser.add_argument("--output", type=Path, help="default: <session>/live-analysis")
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
    if args.csi_run is not None:
        if args.session is not None:
            parser.error("give --session or --csi-run, not both")
        folder = args.csi_run
        frames_path = (
            None if args.camera_run is None else args.camera_run / "video_frames.csv"
        )
    else:
        if args.camera_run is not None:
            parser.error("--camera-run needs --csi-run")
        folder = args.session or newest_session()
        if folder is None or not (folder / "session.json").is_file():
            parser.error(f"no live-test session in {SESSIONS}; run the live test first")
        description = json.loads((folder / "session.json").read_text())
        args.csi_run = ROOT / description["csi_run"]
        args.csi_model = args.csi_model or description.get("csi_model")
        frames_path = folder / "video_frames.csv"
    if args.onsets is None and (folder / "onsets.csv").is_file():
        args.onsets = folder / "onsets.csv"
    print("Session:   ", folder)
    print("CSI run:   ", args.csi_run)
    if args.camera_run is not None:
        print("Camera run:", args.camera_run)
    print("Onsets:    ", args.onsets or f"none (put onsets.csv in {folder})")
    output = args.output or folder / "live-analysis"
    (output / "figures").mkdir(parents=True, exist_ok=True)
    trials = read_trials(args.csi_run / MARKERS)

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
        if frames_path is not None and frames_path.is_file():
            frames = pl.read_csv(frames_path)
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
