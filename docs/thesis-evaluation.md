# Thesis evaluation

The thesis evaluates the principal-component spectrum pipeline (`pcspec_gru`,
`pcspec_lstm`, `pctcn`) against a camera (pose) baseline, offline by
leaving one subject out and then live on a new subject. This page states the
fixed decisions, how each step runs and what it writes. Other models and
experiments in the repository are outside the thesis evaluation.

## Fixed decisions

| Item | Decision |
| --- | --- |
| CSI datasets | `khaelano`, `akmal`, `rafly`, `arifki` (scenarios), `stand_khaelano`, `stand_akmal`, `stand_rafly` (standing, belong to their subject), `empty_room`; never `random_activity` or `continuous_non_fall`; `KEEP_SPLIT = ()` |
| Unit | Attempt (trial). Its score is its highest window probability (`attempt_scores(..., consecutive=1)`) |
| Decision | Score ≥ 0.5, offline and live; no calibration |
| Windows | 2, 4 and 6 s |
| Models | CSI: `pcspec_gru`, `pcspec_lstm`, `pctcn`; camera: `pose_gru`, `pose_lstm`, `pose_tcn` |
| Seeds | 42–46 for both systems (tuning: 42) |
| Tuning | Random search, 20 configurations, validation balanced log loss |

Settings carried over from the PC-spectrum runs without being part of
the list above: signed-difference input, burst-centred training and validation
positives (test windows keep the cue rule), the seed-42 stratified attempt
split (20 % test, 20 % validation) and `TRAINING_CONFIG` (batch 32, 30 epochs,
patience 5, gradient clip 1, checkpoint `balanced_log_loss`) for all three CSI
models.

Further choices, made on 12 December within the fixed decisions:

- Burst-centred positives for both systems, as in the PC-spectrum runs.
- The deployed model is the seed-42 run of the best configuration, so no
  test result influences the deployed model.
- Live, a window belongs to a trial when its centre lies in the action
  interval, as offline windows are labelled by their centre; trials use a 3 s
  countdown, 8 s action and 5 s recovery.
- The 10 `arifki` falls without video (trials 221–224 and 227–232, recorded
  after the camera stopped) are excluded from the camera evaluation entirely:
  training, validation, testing and the final model. They stay in the CSI
  evaluation, where their data is complete.
- The live test runs on one machine, both detectors on its CPU (below). For
  that, the camera uses YOLO11n-pose since 14 December; YOLO11x-pose (the
  13 December results) needs an NVIDIA GPU for live use.

## Offline CSI evaluation (leave one subject out)

`tools/thesis/csi_evaluation.py loso` runs four rounds. Each round holds out
every attempt of one subject with their standing session: `("akmal",
"stand_akmal")`, `("khaelano", "stand_khaelano")`, `("rafly", "stand_rafly")`,
`("arifki",)` (`hold_out_dataset`). The other attempts keep the seed-42 split;
its test share joins training, which leaves about 80:20 training to
validation by attempt (588:146 to 591:151 per round), `empty_room` included.
The models, training loop and export are the cells of
`notebooks/03_csi_training.ipynb`, loaded into the driver's process.

```sh
# Full campaign: 4 rounds x 3 models x 3 windows x (20 tuning + 5 seed runs)
uv run --no-sync python tools/thesis/csi_evaluation.py loso
# Smoke run: one round, one window, one seed, two configurations, two epochs
uv run --no-sync python tools/thesis/csi_evaluation.py loso --rounds akmal \
    --windows 4 --seeds 42 --configurations 2 --epochs 2
```

`--run DIR` resumes a run: finished trainings (`metrics.json`) are reused and
the manifest's `resumed` list records the code that continued it.

The driver sets `cache_front_end`: the spectrum front end has no parameters
and draws no random numbers, so `03_csi_training`'s `SpectrumCache` computes it once
per window and normalizer instead of in every epoch. A training then takes a
few seconds instead of about a minute. The run of 12 December was started
without the cache and resumed with it after 67 trainings; ten of those
(all three models, 2 s, tuning and seed runs), repeated with the cache, gave
bit-identical loss histories and weights, and identical test predictions for
the three seed runs among them.
A run directory `artifacts/notebooks/thesis_csi/<run-id>/` holds
`manifest.json` (settings, input hashes, search space and the sampled
configurations), and per round `window_split.parquet` (with test),
`tuning_split.parquet` (without the held-out subject) and the normalizers.
Per round, window and model, `tuning/<nn>/` holds the 20 tuning runs,
`tuning.csv` their scores, `best.json` the winner, and `seed-<s>/` the final
runs with test window predictions (`<model>-<w>s-test-predictions.parquet`) and
their attempt table (`attempts.parquet`). `runs.csv`, `scenario_errors.csv`,
`attempt_counts.csv` and `missing_attempts.csv` summarise the run.

Test attempts per round and window (falls / non-falls):

| Round | 2 s | 4 s | 6 s | Without a 6 s window |
| --- | --- | --- | --- | --- |
| `akmal` (+ standing) | 239 (87 / 152) | 239 | 239 | none |
| `khaelano` (+ standing) | 240 (88 / 152) | 240 | 240 | none |
| `rafly` (+ standing) | 240 (88 / 152) | 240 | 239 (88 / 151) | 1 `sit_to_stand` |
| `arifki` | 232 (88 / 144) | 232 | 224 (85 / 139) | 3 `sit_to_walk`, 2 `sit_to_fall`, 1 each `sit_to_stand`, `stand_to_walk`, `walk_to_fall` |

An attempt of about 8 s has one 6 s candidate window, and the attempt-start
bound drops it when its first sample lies up to 1 ms before the cue
([project knowledge](project-knowledge.md)). The run lists these attempts in
`missing_attempts.csv`. `empty_room` attempts are never tested.

## Camera evaluation

`04_camera_pose.ipynb` runs the same procedure on the three subjects recorded
with video, `khaelano`, `rafly` and `arifki`: three rounds, the CSI windows of
the default export, the same seed-42 split of these three sessions, burst
labels, tuning, seeds and metrics. `akmal`, the standing sessions and
`empty_room` have no video, so camera training lacks them and camera test sets
lack the standing attempts (232 per round, 222 for `arifki`; at 6 s 231 for
`rafly` and 214 for `arifki`). Run it from the notebook, or headless:

```sh
uv run --no-sync jupyter nbconvert --to notebook --execute \
    --ExecutePreprocessor.timeout=-1 \
    notebooks/04_camera_pose.ipynb --output-dir <scratch>
CAMERA_SMOKE=1 uv run --no-sync jupyter nbconvert ...   # smoke run
```

A run writes `artifacts/notebooks/04_camera_pose/<run-id>/` with
`<round>/<w>s/<model>/seed-<s>-test-predictions.parquet`, `tuning.csv`,
`best.json`, `runs.csv`, `scenario_errors.csv`, `attempt_counts.csv` and
`missing_attempts.csv`.

Ten `arifki` attempts, all falls (trials 221–224 and 227–232), have no video
frame and are excluded (`excluded_attempts.csv`); they are dropped after the
split is drawn, so every other attempt keeps its place. A first run on
12 December (`20261212T160038399428Z`, superseded) kept them with empty pose
input. `pose_lstm` then called all 10 a fall in the `arifki` round, from the
absence of a person alone, and they counted as true positives. That run
selected `pose_lstm` at 6 s; the rerun without the ten attempts
(`20261212T170457688295Z`, YOLO11x-pose) selected `pose_tcn` at 6 s. The
current run, `20261214T050949117656Z`, uses YOLO11n-pose. Its selection tied
four ways on wins; the accuracy tie-break selects `pose_lstm` at 6 s (mean
accuracy 0.882 against 0.879 for `pose_tcn` at 4 s)
([results](reports/thesis-loso-2026-12-14.md)).

## Tuning

`fall_detection.analysis.tuning` serves both systems. One draw of 20
configurations (sampling seed 42) is used for every model, window and round:
learning rate log-uniform in [1e-4, 3e-3], hidden size or channels in {32, 64,
128}, dropout uniform in [0, 0.5]. TCN dilations stay (1, 2, 4, 8). In each
round every configuration is trained with seed 42 on the training attempts and
scored by the validation balanced log loss of its checkpoint; the held-out
subject's windows are not in the tuning split. The lowest score wins (ties
keep the earlier configuration) and is trained with seeds 42–46. The
retrained seed-42 run must reproduce its tuning score; the driver warns if it
does not. Dropout acts on the pooled summary before the output layer of the
CSI models; the camera models apply it as before (after the projection and
before the head, or inside each convolution block).

## Metrics, aggregation and selection

`fall_detection.analysis.attempt_metrics` computes, per run and at 0.5: TP,
FP, TN and FN over attempts; accuracy, precision, recall, specificity and F1
(`2 TP / (2 TP + FP + FN)`). A rate with a zero denominator is NaN, stays NaN
through the means and is listed in `undefined_rates.csv`. Per-scenario errors
use `activity_label` (`<start>_to_<end>`, split into start and end activity;
`stand` and `non_fall` have no transition).

```sh
uv run --no-sync python tools/thesis/aggregate.py \
    --csi artifacts/notebooks/thesis_csi/<run> \
    --camera artifacts/notebooks/04_camera_pose/<run> --output <dir>
```

The script recomputes every run from its saved test windows and checks them
against `runs.csv`. Per system, model and window:

1. Rates: mean over seeds within each subject, then mean ± sample SD
   (`ddof=1`) across subjects (`summary.csv`, `per_subject.csv`).
2. Confusion matrix: cells averaged over seeds within each subject, then summed
   over subjects (`confusion.csv`, `figures/confusion-*.png`); their total is
   the number of test attempts.
3. Per-scenario errors in the same order (`scenario_errors.csv`).
4. Selection: among the nine combinations of a system, the highest mean
   accuracy, precision and recall each give one win (all combinations tied at
   the best value get it). The most wins is selected (`selection.json`). If
   several share the most wins, the highest mean accuracy among them is
   selected (decided 14 December, when the camera tied four ways). Only a tie
   on accuracy as well selects nothing: the script prints the tied
   combinations and exits with status 3.

Two more scripts explain the results without changing them: threshold and
window-rule checks, paired errors, and the selection without the tested subject
([report](reports/thesis-evaluation-report-2026-12-13.md)).

```sh
uv run --no-sync python tools/thesis/report_analysis.py --csi <run> --camera <run> \
    --selection <aggregate>/selection.json --output <aggregate>/report
uv run --no-sync python tools/thesis/report_figures.py <aggregate>/report <dir>
```

## Final models

After the selection, each system's model is trained on every attempt of its
datasets, about 80:20 training to validation without a test split (the
split's test share joins training after burst labelling), with the same
tuning; the seed-42 model of the best configuration is exported.

```sh
uv run --no-sync python tools/thesis/csi_evaluation.py final --model <m> --window <w>
```

The export is `03_csi_training`'s cell: the ONNX head, verified against PyTorch and
the Rust front end, published to `artifacts/model/<model>/`. Publishing
replaces that family's directory; the live detector's default
(`DEFAULT_MODELS` in `src/fall_detection/apps/live/detection.py` and the Rust
backend default) must then name the new model, and `artifacts/model/pcspec_gru`
must be removed if another family is selected. For the camera, run

```sh
uv run --no-sync python tools/thesis/camera_final.py \
    --run artifacts/notebooks/04_camera_pose/<run> --model <m> --window <w>
```

which executes `04_camera_pose` without its campaign section (setting
`FINAL_MODEL` in the notebook's last section does the same interactively);
it writes
`artifacts/model/camera/` (ONNX, manifest, tuning records and a copy of the
pose weights). Then version both bundles: `uv run dvc add artifacts/model`,
commit `artifacts/model.dvc` and `uv run dvc push`.

## Live test

The live test evaluates the CSI system only. The phone camera records the
session for documentation and for the fall-onset annotation; no camera model
runs live.

### Live-test machine

The detector, the recording and the trial markers share the host clock, so
they run in one program on one machine. The CSI detector uses `--backend cpu`
(its WebGPU path was qualified for the laptop's AMD GPU). On that machine
(Linux):

1. Clone the repository, install Rust and uv, then
   `uv sync --extra analysis --extra radio --extra detect` (builds the native
   extension) and `uv run dvc pull artifacts/model.dvc` for the published CSI
   bundle.
2. Give the user access to the gateway's serial port (the `dialout` group)
   and check the radios with `uv run --no-sync csi-radio check`.
3. Create the camera device once after boot:
   `sudo modprobe v4l2loopback video_nr=10 card_label=phone exclusive_caps=1`.
   Place the phone in landscape so that the whole activity area, mattress
   included, stays in view.

Protocol `configs/collection/live_test.json`: 24 cued trials, front direction
only, 12 falls and 12 non-falls (walk→fall, stand→fall, sit→fall 4 each;
walk→stand, walk→sit, stand→walk, stand→sit, sit→walk, sit→stand 2 each) in
equipment order, countdown 3 s, action 8 s, recovery 5 s.

### Running it

```sh
uv run --no-sync python tools/thesis/live_test.py
```

The live-test console runs `pcspec_gru-6s` in-process (CPU, threshold 0.5, no
calibration) and starts scrcpy with the phone camera as source
(`--video-source=camera --camera-id=2 --camera-fps=30`) unless a scrcpy
already feeds `/dev/video10`. It shows the camera feed, the raw CSI amplitude
of the four receivers and the latest window, the fall score over time with
the action intervals shaded, the current prediction, and the current trial
with its phase and time left. A performer screen (full screen on a second
display) shows the cues only. Per trial: Start trial (Space), countdown,
action, recovery; the trial's windows are then decided and its prediction is
shown, and the operator accepts it (A) or marks it invalid (X) when the
movement was not performed as cued. A trial without a usable window is
invalid at once. Invalid trials are repeated.

Each session writes one folder, `data/experiments/live-test/<time>/`:
`video.avi` (the frame index and host times drawn into each frame),
`video_frames.csv` (frame index, host monotonic and wall time, video file),
`trials.jsonl`, `session.json`
(names the CSI run directory under `data/experiments/detector/`, which holds
the predictions, the same markers and the gateway journals) and, when the
console started it, `scrcpy.log`. A dry run without radios and phone:
`--replay-capture <detector run> --camera-source <video file>`.

The camera recovers on its own. When it gives no frame for 3 s, or its
reader stops (scrcpy exited, phone unplugged), the console closes it,
restarts scrcpy if it no longer runs, and reopens the camera into
`video-2.avi`, `video-3.avi`, …. Frame indices continue in the one
`video_frames.csv`, and every frame keeps its host monotonic time, so the
video stays on the CSI clock across a reconnect; the gap simply has no frames.
`trials.jsonl` gets `camera_lost` and `camera_resumed` rows, and a trial
whose attempt overlaps a gap shows a warning at review: mark it invalid to
repeat it with video.

`trials.jsonl` rows: `trial_started` at the action cue, `trial_ended` when the
action time ends, then `trial_accepted` or `trial_invalid`; each holds
`host_monotonic_ns`, the detector's clock, and `wall_ns`. A window belongs to
a trial when its centre lies in `[trial_started, trial_ended)`
(`--rule overlap` counts any overlap). A trial is a fall when any of its
windows scores ≥ 0.5. Unknown windows (a receiver below 70 % coverage) are
ignored by default; `--unknown non_fall` scores them 0.

### CSI latency and the onset annotation

`T_deteksi` is the host time at which the first window ≥ 0.5 in a fall trial
was published (`published_ns`), not its end. `T_awal` is annotated from the
session's `video.avi` into `onsets.csv` in the session folder:

| Column | Meaning |
| --- | --- |
| `trial`, `attempt` | As in `trials.jsonl` (the accepted attempt) |
| `onset_frame` | Frame index of the onset, as drawn into the frame and in `video_frames.csv`; unique across `video*.avi` |
| `onset_video_seconds` | Or: position in `video.avi`, converted with its mean frame rate; refused when a reconnect split the recording |
| `onset_wall_ns` | Or: host wall-clock time in nanoseconds |
| `annotator`, `note` | Optional |

Give exactly one onset column per row. Frame times are host read-completion
times on `CLOCK_MONOTONIC`, the clock of `published_ns`, so the latency does
not depend on wall-clock adjustments; `onset_wall_ns` is converted with the
median wall-minus-monotonic offset of the marker rows.

### Network metrics

Per receiver, from the CSI run's gateway journals, per trial and per session:
`N_received` is the number of unique transmitter sequence numbers the
receiver delivered to the host, `N_sent` the span of the transmitter's counter
over all receivers' samples in the interval, `f = N_received / t` in Hz and
`r = (N_sent − N_received) / N_sent`, which counts radio loss, scheduled
absence and transport loss together. Sample times are placed on the host
clock from the transmitter counter, its rate fitted to the lower envelope of
batch arrivals.

### Analysis

```sh
uv run --no-sync python tools/thesis/live_analysis.py
```

With no options it analyses the newest session folder, with its `onsets.csv`
when present (without it, latency is skipped), and writes to
`<session>/live-analysis/`: `trials.csv`, `metrics.csv` and the confusion
figure (single values), `latency.csv`/`latency.json` (mean, min and max over
correctly detected falls with an onset), `network_trials.csv` and
`network_session.csv`. `--session` picks another session; runs made without
the console are analysed with `--csi-run` (and `--camera-run` for a camera
detector run).

## Limits

- Offline, a fall attempt keeps only its action-cue windows, while a non-fall
  attempt also keeps its preparation and resting windows; live, every window
  centred in the trial counts.
- The camera and CSI test sets differ (no `akmal`, no standing attempts for the
  camera), and the camera view changed between sessions.
- Tuning uses one seed, so a configuration's validation score includes seed
  noise.
