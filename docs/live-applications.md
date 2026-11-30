# Live view and collection code

`csi-live` (live view with optional detection) and the collection console of
`csi-sessions` share radio setup, buffer selection, plotting and transport
diagnostics. Rust owns the radio session; Python moves accepted records to
recording sinks and display buffers. Collection activities, artifact writing
and trial timing use the recording engine and its adapters.

| Module | Responsibility |
| --- | --- |
| `radio/live.py` | Resolve settings, start `NativeAcquisition`, deliver accepted records to sinks and receiver buffers, map native health to status, diagnostics and telemetry |
| `radio_transport::session` (`src/native/radio_core/`) | Gateway preparation and relay recovery, startup, journal-before-ACK acceptance, capture mapping, availability bins, restarts |
| `radio_transport::quality`, `radio/records.py`, `radio/native.py` | Duplicate-capture removal and delivery counters; the Python record type (`CsiRecord`, backed by a Rust record, with lazy array views) and backend access |
| `radio/recording_io.py` | Native bounded recording worker; periodic batched disk writes |
| `apps/common/live.py` | Compose the dashboard and transport panel; limit diagnostics to four updates per second |
| `apps/common/pacing.py` | Shared display rates, timer intervals and the `--fps` option |
| `apps/common/qt.py` | Create the `QApplication` and report a missing PySide6 install uniformly |
| `apps/common/rendering.py` | Numerical preparation and a bounded one-snapshot/one-frame cache |
| `apps/common/gaps.py` | Receiver-by-time heatmap of CSI availability at delivery deadlines |
| `apps/live/app.py` | Parse `csi-live` options, validate the radio configuration before Qt opens, run headless detection |
| `apps/live/window.py` | Run one engine at a time on the gateway: `LiveRadio` and the dashboard with no model, the native detector with models; the toolbar model menu and apply button |
| `apps/live/detection.py`, `detection_view.py` | Detector configuration, library and bundle checks without Qt; the detection page (scores, raw stream, window previews, calibration) |
| `apps/sessions/app.py`, `shell.py` | CLI, library navigation, and background recording and archive lifecycle |
| `apps/sessions/console/`, `review/` | Operator controls, performer screen, queue editor, and recorded CSI/video review with autosave |
| `recording/engine.py`, `state.py`, `log.py` | Collection commands, phase deadlines, replay, and durable event writing |
| `recording/runner.py`, `radio_port.py`, `video.py` | Input lifecycle, health reporting, receiver coverage, and segmented video |
| `recording/plan.py`, `views.py` | Validated plan revisions and immutable console and performer view models |

The live view writes no CSV: Rust journals every accepted record, and
`--output-dir` only selects where the journal (`transport/gateway/<run>`) goes;
it defaults to `data/experiments/viewer/`, outside the DVC-tracked `data/raw/`,
and Git ignores that folder. Detector starts write `native-<timestamp>` folders
below the same option, by default under `data/experiments/detector/`.
The collector journals into its session directory.

The gateway serial port admits one reader (the native session opens it with
`TIOCEXCL`), so `csi-live` never runs the live view and the detector together.
Applying a new model selection stops the running engine, waiting for its
acquisition to close, before the next one opens the port. The dashboard's trace
count, inspected subcarrier and window length carry over to the next live-view
start. A failed start leaves the window open with the error above the plots;
pressing the toolbar button retries.

`LiveRadio` binds configured identities during construction. Opening the
physical port happens after setup. The recording worker starts the engine and
inputs after the setup form is accepted. During shutdown the engine ends any
active attempt and blocks new starts. The worker stops the inputs, drains final
camera segment events, then closes the log and releases its lock. A paused
session can be resumed or sealed from the library.

During a lost radio link, Rust ends the failed run and retries with a fresh
journal and clock fit. The interruption callback posts to the collection
engine, which invalidates an active attempt independently of the display timer.
The radio adapter reports receiver and clock readiness and measures coverage
from finalized availability bins. The app renders immutable snapshots. The
engine drives phase deadlines and disk checks. See the
[automatic radio recovery guide](automatic-radio-recovery.md).

Preview work remains optional when acquisition falls behind. The render cache
holds only one receiver/window snapshot and one prepared frame. It reuses arrays
when display controls change without new CSI. Receiver, window, phase-mode or
buffer-content changes invalidate the appropriate cache. Cold LTF preparation is
spread across ticks (at most 16 records / about 8 ms per tick), so receiver
switches do not prepare a whole window at once. Old receiver traces are cleared
while the next window prepares. Optional plotting pauses while more than 512
accepted records await Python delivery; acquisition, journaling and ACKs do not
wait for Python. See the [live backlog investigation](reports/gateway-preview-backlog-2026-11-03.md)
for the earlier USB-queue policy and the
[native processing design](rust-radio-pipeline.md) for thread ownership.
Buffer receive counts
identify changes even when sequence IDs repeat or restart. Raw recording,
calibration, timestamp mapping, missing values and recorded CSI are independent
of the preview cache.

## CSI gap heatmap

The live view of `csi-live` and **Radio details** in the `csi-sessions` console
both include a **CSI gaps** tab. Each row is one configured receiver. The
columns follow a common synchronized capture-time axis
relative to the current host monotonic time. The window control selects one to
ten seconds of history. The receiver selector still selects the phase/amplitude
stream; the gap tab always compares all receivers.

The heatmap reads the availability grid of the current native run. Its bin width and
delivery allowance come from `transport.bin_hz` and `transport.delivery_grace_ms`
in `configs/radio.json`: the current settings use 20 ms bins and a deadline
900 ms after each bin ends. Colors distinguish:

- Green: at least one CSI record for that capture interval arrived by its deadline.
- Red: no CSI record was available by the deadline.
- Amber: an empty interval is still within its delivery allowance.
- Gray: the interval precedes the run or no timing history is available.

This shows empty time intervals, not individual missing packets or invalid phase
subcarriers. A green bin may still contain packet loss. Empty bins can include
scheduled off-channel upload pauses and late delivery; they do not identify a
physical cause. A record arriving after the deadline does not recolor a red bin,
matching the immutable causal availability journal.

The Rust grid retains a bounded ten-second count history and journals each
finalized bin to `availability.jsonl`. The UI copies counts without advancing
the grid, changing recording or calculating phase. It updates only the active
gap tab, at most four times per second, and respects the preview pause. Time
advances during receiver silence while preview is allowed. A restarted run
publishes a new grid. Rust unit tests cover deadlines, late packets and bounded
history; Python tests cover display classification, backlog pauses and grid
replacement. Live hardware load remains unmeasured.

## Verification and performance scope

Tests exercise `LiveRadio` with a scripted native acquisition, complete Qt
entry points with real offscreen windows, partial startup and shutdown failures,
receiver selection, cache invalidation and immediate health-loss handling.
`tests/radio/test_native_session.py` runs the real Rust session against a fake
gateway on a pseudo-terminal: startup, journal-before-ACK, rounds, availability,
duplicate removal, restart after lost gateway status, waiting for an unplugged
gateway node and retrying a persistent identity mismatch.
These tests do not exercise radio timing, USB behavior or firmware.
`tests/radio/test_live_apps.py` switches `csi-live` from live view to detection
and back with scripted inputs. `tests/apps/sessions/test_app.py` exercises the
collection console, library and review in Qt. A separate ten-trial simulation
covers crash, resume, sealing and analysis. The
[verification report](reports/sessions-rewrite-2026-11-30.md) describes the live
four-receiver capture and camera check.

A local offscreen comparison on 3 November 2026 used 1,200 synthetic HE20 records,
a three-second visible window and 80 forced display-control refreshes after
warming the data. Median refresh work decreased from 20.50 ms to 5.59 ms; p95
was 21.15 ms before and 7.45 ms after. This excludes painting, radio acquisition
and recording, and does not establish higher live throughput or frame rates.
The cache avoids repeated snapshot construction in this specific workload.
The benchmark script that produced these numbers has been removed, so the figures
are historical and cannot be reproduced from the current tree. Run the test suite
with `uv run pytest -q`.

Fresh-data and receiver-switching tests are separate from this warmed-cache
comparison; their hardware evidence is in the backlog investigation. Camera load
and longer hardware soaks remain separate qualification tasks.
