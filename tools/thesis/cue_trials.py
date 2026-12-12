"""Cue the live-test trials and mark them in both detectors' logs.

Runs ``configs/collection/live_test.json`` (24 trials, front direction, 12
falls and 12 non-falls) in a terminal while ``csi-live`` and
``python -m fall_detection.apps.camera`` are running. Each trial: Enter starts
the countdown; the action cue starts the trial (``trial_started``) and ends
after the protocol's action time (``trial_ended``); the recovery follows.
The tool then waits until both detectors have published every window whose
centre lies in the trial, and checks that each system scored at least one
(unknown windows are ignored by default). The operator accepts the trial or
marks it invalid; a trial is also invalid when a system has no usable window.
An invalid trial is repeated at once as the next attempt.

Scores are never shown, so accepting or rejecting a trial cannot depend on the
detection outcome. Every row of ``trials.jsonl`` holds the host monotonic time
(the detectors' clock) and the wall-clock time and is written to both run
directories. Restarting the tool on the same directories continues after the
last accepted trial.

Run from the repository root::

    uv run --no-sync python tools/thesis/cue_trials.py \
        --csi-run data/experiments/detector/native-<stamp> \
        --camera-run data/experiments/camera/camera-<stamp> --participant P01
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import polars as pl

from fall_detection.analysis.live_test import (
    MARKERS,
    PREDICTIONS,
    UNKNOWN_POLICIES,
    WINDOW_RULES,
    assign_windows,
    decide_trials,
    read_predictions,
    read_trials,
)
from fall_detection.protocol.loader import load_protocol

PROTOCOL = ROOT / "configs/collection/live_test.json"
PUBLICATION_WAIT_S = 3.0
"""Extra wait for the last window of a trial after its centre passes."""


def newest(folder: Path, pattern: str) -> Path | None:
    """Newest run directory matching ``pattern``, if any."""
    runs = sorted(path for path in folder.glob(pattern) if path.is_dir())
    return runs[-1] if runs else None


class Markers:
    """Append marker rows to every run directory's ``trials.jsonl``."""

    def __init__(self, runs: list[Path]) -> None:
        self.paths = [run / MARKERS for run in runs]

    def write(self, event: str, **fields) -> dict:
        """Write one row stamped with both host clocks."""
        row = {
            "event": event,
            "host_monotonic_ns": time.monotonic_ns(),
            "wall_ns": time.time_ns(),
            **fields,
        }
        line = json.dumps(row) + "\n"
        for path in self.paths:
            with path.open("a") as stream:
                stream.write(line)
                stream.flush()
        return row


def window_seconds(model_id: str) -> float:
    """Window length of a ``<family>-<seconds>s`` model ID."""
    return float(model_id.rsplit("-", 1)[1].rstrip("s"))


def check(run: Path, model: str | None, trial: dict, args) -> tuple[bool, str]:
    """Wait for a trial's windows in one system and report if any is usable."""
    path = run / PREDICTIONS
    deadline = time.monotonic() + args.timeout
    while True:
        if path.is_file():
            predictions = read_predictions(path, model)
            if predictions.height:
                model_id = predictions["model_id"][0]
                half = int(window_seconds(model_id) / 2 * 1e9)
                # Windows centred before the trial end have ended by end + half.
                if predictions["end_ns"].max() >= trial["end_ns"] + half:
                    break
        if time.monotonic() > deadline:
            return False, "no windows published after the trial"
        time.sleep(0.25)
    attempts = pl.DataFrame([trial]).with_columns(
        pl.col("start_ns", "end_ns").cast(pl.Int64)
    )
    windows = assign_windows(predictions, attempts, rule=args.rule)
    decided = decide_trials(windows, attempts, unknown=args.unknown).row(0, named=True)
    message = (
        f"{decided['usable_windows']} usable of {decided['windows']} windows "
        f"({decided['unknown_windows']} unknown)"
    )
    return bool(decided["valid"]), message


def countdown(seconds: float, label: str) -> None:
    """Print a whole-second countdown."""
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        print(f"\r  {label} {left:4.1f} s ", end="", flush=True)
        time.sleep(min(0.1, left))
    print(f"\r  {label} done      ", flush=True)


def main() -> None:
    """Run the protocol from the first trial without an accepted attempt."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--protocol", type=Path, default=PROTOCOL)
    parser.add_argument("--csi-run", type=Path, help="csi-live run directory")
    parser.add_argument("--camera-run", type=Path, help="camera detector run directory")
    parser.add_argument("--csi-model", help="model ID in the CSI log (if several)")
    parser.add_argument("--participant", required=True)
    parser.add_argument("--unknown", choices=UNKNOWN_POLICIES, default="ignore")
    parser.add_argument("--rule", choices=WINDOW_RULES, default="centre")
    parser.add_argument(
        "--timeout", type=float, default=15.0, help="seconds to wait for windows"
    )
    parser.add_argument(
        "--no-camera", action="store_true", help="run with the CSI detector only"
    )
    args = parser.parse_args()
    csi = args.csi_run or newest(ROOT / "data/experiments/detector", "native-20*")
    camera = None
    if not args.no_camera:
        camera = args.camera_run or newest(
            ROOT / "data/experiments/camera", "camera-20*"
        )
    if csi is None or (camera is None and not args.no_camera):
        parser.error(
            "no CSI or camera run directory found; pass --csi-run/--camera-run"
        )
    systems = {"csi": (csi, args.csi_model)}
    if camera is not None:
        systems["camera"] = (camera, None)
    protocol = load_protocol(args.protocol)
    markers = Markers([path for path, _ in systems.values()])
    print("Writing markers to:", *(str(m) for m in markers.paths), sep="\n  ")

    done: dict[int, int] = {}
    previous = csi / MARKERS
    if previous.is_file():
        trials = read_trials(previous)
        for row in trials.iter_rows(named=True):
            done[row["trial"]] = max(done.get(row["trial"], 0), row["attempt"])
        accepted = set(trials.filter(pl.col("status") == "accepted")["trial"])
    else:
        accepted = set()
    markers.write(
        "session_started",
        protocol_id=protocol.protocol_id,
        protocol_sha256=hashlib.sha256(args.protocol.read_bytes()).hexdigest(),
        participant=args.participant,
        unknown=args.unknown,
        rule=args.rule,
        systems={name: str(path) for name, (path, _) in systems.items()},
    )
    for trial in protocol.trials:
        if trial.ordinal in accepted:
            continue
        scenario = trial.scenario
        expected = "fall" if scenario.activity_label.endswith("_fall") else "non_fall"
        while True:
            attempt = done.get(trial.ordinal, 0) + 1
            done[trial.ordinal] = attempt
            print(
                f"\nTrial {trial.ordinal}/{len(protocol.trials)} attempt {attempt}: "
                f"{scenario.title}\n  {scenario.instruction}\n"
                f"  equipment: {scenario.attributes.get('equipment', '-')}"
            )
            if input("  Enter to start, q to quit: ").strip().lower() == "q":
                markers.write("session_paused", trial=trial.ordinal)
                return
            countdown(scenario.countdown_seconds, "get ready")
            print("  >>> GO:", scenario.activity_label.replace("_", " "), flush=True)
            started = markers.write(
                "trial_started",
                trial=trial.ordinal,
                attempt=attempt,
                scenario_id=scenario.id,
                activity_label=scenario.activity_label,
                expected=expected,
            )
            countdown(scenario.action_seconds, "action")
            ended = markers.write("trial_ended", trial=trial.ordinal, attempt=attempt)
            countdown(scenario.recovery_seconds, "recovery")
            window = {
                "trial": trial.ordinal,
                "attempt": attempt,
                "start_ns": started["host_monotonic_ns"],
                "end_ns": ended["host_monotonic_ns"],
                "status": "open",
                "target": int(expected == "fall"),
            }
            problems = []
            for name, (path, model) in systems.items():
                ok, message = check(path, model, window, args)
                print(f"  {name}: {message}")
                if not ok:
                    problems.append(f"no usable {name} window")
            if problems:
                reason = "; ".join(problems)
                markers.write(
                    "trial_invalid", trial=trial.ordinal, attempt=attempt, reason=reason
                )
                print(f"  INVALID ({reason}); repeat the trial")
                continue
            answer = input(
                "  Enter to accept, x if the trial was not performed as cued: "
            )
            if answer.strip().lower() == "x":
                markers.write(
                    "trial_invalid",
                    trial=trial.ordinal,
                    attempt=attempt,
                    reason="operator",
                )
                print("  repeat the trial")
                continue
            markers.write("trial_accepted", trial=trial.ordinal, attempt=attempt)
            break
    markers.write("session_ended")
    print("\nAll trials accepted.")


if __name__ == "__main__":
    main()
