# Live fall detection with CSI

`csi-live` scores the last 6 s of CSI every 250 ms with the exported model under
`artifacts/model/`. The published bundle, and the default, is `pcspec_gru-6s`:
the model the [thesis evaluation](reports/thesis-loso-2026-12-13.md) selected. It
accepts `pcspec_gru`, `pcspec_lstm` and `pctcn` at 2, 4 and 6 s once they are
exported. Rust owns acquisition, preprocessing, inference and logs; Python
supplies controls and displays results.

```sh
uv sync --extra radio --extra detect
uv run csi-live                            # live view; pick a model in the window
uv run csi-live --models pcspec_gru-6s     # start with detection
uv run csi-live --headless --duration 30 --models pcspec_gru-6s
```

In the window, tick a model in the **Model** menu and press **Start detection**;
**None — view live data only** returns to the dashboard. The gateway admits one
reader, so the window stops one engine before it starts the next. Models without a
bundle are disabled, and the tooltip names the cause.

The model has not been trained on fast non-fall movement, and how it reacts to
some is untested. For the live test, with its fixed threshold of 0.5, camera
detector and trial markers, follow the
[thesis procedure](thesis-evaluation.md#live-test).

## Replay without hardware

`--replay-capture` streams recorded native captures through the same pipeline
in real time instead of opening the gateway. Each capture directory needs
`radio.cgcf` and its `transport/gateway/<run>/` journal; consecutive captures
start new segments. `--replay-speed` changes the pace and `--replay-repeat`
loops. Both the GUI and `--headless` work; headless exits when the replay
finishes. Replay always runs through the detector: without `--models` the
window starts with `pcspec_gru-6s`, and headless replay needs `--models`.

```sh
uv run dvc pull data/experiments/detector/native-capture-20261112-c.dvc
uv run csi-live --replay-capture data/experiments/detector/native-capture-20261112-c
```

The detection page also shows a scrolling heatmap of the last ten seconds of raw CSI
magnitudes from all four receivers, redrawn at about 30 frames per second as
packets arrive. Below it, two heatmaps show the latest window of a selected
model: its raw magnitudes and the normalized model input (signed
differences in standard units). Scores and window previews change once per hop.
Transparent cells are missing samples. The backend keeps the raw stream and
previews only for the GUI (`preview` in the native configuration).

Captures B and C replay; capture A lacks reference timing evidence. The
`live_detect` example in `radio_detection` (`cargo run -p radio-detection --example live_detect`)
runs the same backend from a JSON configuration without Python.

## Installation calibration

Not used in the thesis. `csi-live` can set a threshold from ten prompted non-fall
movements: press **Start movement**, move, press **Stop movement**, then stay still
until the countdown ends. The threshold then lets at most two of the ten alarm,
and is saved to `calibration.json` in the run folder. `--calibration FILE` loads
it again, for the same bundle and settings only. Without a calibration the
threshold is `--threshold` (default 0.5).

## Runtime

The backend defaults to WebGPU through ONNX Runtime 1.31.1, the separately
packaged WebGPU provider 0.5.0, Dawn and Vulkan. Both libraries are found in
the environment; `ORT_DYLIB_PATH` and `ORT_WEBGPU_PLUGIN`, or `--ort-library`
and `--webgpu-plugin`, override discovery. The only AMD WebGPU adapter is
selected automatically; `--adapter-id` picks one by PCI device ID. Warmup
fails if a model's main operator does not run on WebGPU. `--backend cpu` selects
CPU explicitly; GPU failures never fall back to CPU silently. A CPU session uses at most four
threads and does not spin.

Preprocessing uses the documented settings of the current exports: 120 Hz,
centered 0.5-second Hampel span, threshold 3, MAD scale 1.4826 and minimum five
valid observations; consecutive signed difference, then the saved normalizer and
the Rust spectrum front end, whose frame features the ONNX head reads. Inputs contain 980 signals, 980 validity flags and four
receiver-presence flags. On a replayed capture, every live input matched the
offline Python chain bit for bit (`tests/apps/live/test_native_replay.py`).

Each model keeps one latest pending window; one worker runs inference. The hop
defaults to 250 ms. A window is built once its future filter context (0.25 s)
and delivery grace (0.9 s) have passed, so results arrive about 1.2 s after the
window ends. Coverage below 70% for any receiver, stale input and runtime
errors produce unknown. In the GUI, scores at or above a model's threshold
display a fall candidate; models remain independent. The threshold is the
model's [calibration](#installation-calibration), or `--threshold` (default
0.5) without one; the table shows which. Applying a new selection restarts the
backend. Each start writes to a fresh `native-<timestamp>` directory below
`--output-dir` (default `data/experiments/detector/`): `predictions.jsonl`,
`detector.json`, and raw gateway journals in live mode. Git ignores these
folders; track a run worth keeping with `uv run dvc add`.

A new run, an all-receiver gap of at least one second, or a history overflow
discards buffered samples and starts a new segment and generation; pending
windows from the old segment are dropped. Live acquisition uses the shared
transport session also used by the live view and the collector. After a radio
failure it waits `restart_delay_ms` (2 s), increasing linearly up to
30 s while the radio stays unavailable, and configures a fresh run; identity,
firmware and storage failures are retried every 30 s, and an unplugged gateway
is awaited without starting runs. Health then reports `waiting_for_gateway`.
Only a configuration that is not 120 Hz stops the radio feed. See
[automatic radio recovery](automatic-radio-recovery.md). On 18 November, live
sessions recovered from a gateway USB unplug and from companion relay power
loss; the first relay recovery had exposed a stale-status replay that stopped
the detector, which is now fixed. See the
[hardware check](automatic-radio-recovery.md#hardware-check-18-november-2026).

The spectrum front end takes about 2.6 ms per 6 s window on the CPU. The current
model has not been timed on the laptop's GPU.

Live gateway sessions of up to ten minutes ran on 18 November. Many 4 s
windows were unknown because a receiver's coverage fell below 70%: 35–37% in
two uninterrupted five-minute sessions and 76–78% in a ten-minute session. The
dropouts came mainly from `rx-3` (below 70% in 30–63% of windows) and `rx-4`
(4–41%); `rx-1` and `rx-2` stayed near 0.8. Their cause is undiagnosed.
Sustained operation and detection usefulness still require validation.
