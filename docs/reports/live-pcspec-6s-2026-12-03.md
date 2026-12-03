# `pcspec_gru-6s` in the live detector, 3 December 2026

The live `pcspec_gru` bundle is now a 6 s model, `pcspec_gru-6s`, trained on all
ten `DATASETS` with `random_activity`'s fast non-fall movement weighted 5× in
the loss. It replaces `pcspec_gru-4s` (the bundle of the
[earlier report](live-pcspec-2026-12-03.md)) as the bundle and as the default
model. The recipe follows the
[fast-movement evaluation](random-activity-2026-12-03.md), where 6 s models
with this weight alarmed in 3.0–3.5 % of live-hop decisions on held-out
fast movement against 17.8–24.5 % for the 4 s recipe, at the same attempt AUC.

In short:

- **Bundle.** Seed 42 of `03_training/20261203T152438633379Z`, chosen by the
  earlier rule (lowest validation balanced log loss); test scores were not
  used.
- **Live checks passed.** On capture C every saved input matched the offline
  chain bit for bit, the live logits equalled ONNX Runtime exactly, and the
  head passed the WebGPU placement rule on the NVIDIA GPU.
- **Shorter, not fewer, alarms on fast movement.** On the 5.4 test minutes of
  fast movement, the bundle alarmed in 2.5 % of decisions against 16.8 % for
  the 4 s bundle, but in 9 separate episodes against 10; episodes lasting at
  least 2 s fell from 5 to 1. The detector does not debounce.
- **Later alarms.** A 6 s window ends about 2 s after a 4 s window around the
  same burst.

## Training and choice

`full_split_runs.py` ran the committed `03_training` (`7a779bf`) four times
with the recipe of the evaluation: the signed difference, 6 s windows, burst
labels, the `tonepool` training settings,
`DATASET_WEIGHTS = {"random_activity": 5.0}`, the seed-42 random attempt split
of all ten datasets (split hash `44741b5f90b3…`, equal to the 4 s split since
`62c1b88`), model seeds 42–45. The export cell wrote each head to the run's
`not-published/`. Seed 42 reached a validation balanced log loss of 0.125
(43–45: 0.172, 0.175, 0.224) and was copied to `artifacts/model/pcspec_gru/`.
Its test predictions equal those of the evaluation's `random-weighted5-42-6s`
run (884 windows, largest difference 0.0), so the committed
`DATASET_WEIGHTS` option reproduces the diagnostic patch.

## Checks

- **Export.** ONNX Runtime matched the PyTorch model at batch sizes 1 and 2 to
  1.9e-6, and on the Rust front end's features to 2.4e-6. The head reads
  `[batch, 83, 65]` frame features; the `front_end` block is unchanged.
- **Capture replay** (`capture_replay.py`, the earlier script with 720-frame
  windows). The real detector replayed `native-capture-20261112-c` at
  recording speed on the CPU backend with `pcspec_gru-6s` and
  `tonepool_tcn-4s`:
  - all 18 saved `pcspec_gru-6s` inputs matched the offline chain bit for bit;
  - 17 windows scored and 1 reported coverage;
  - the live logits equalled Python ONNX Runtime on the same features exactly
    and matched the float64 PyTorch checkpoint to 2.0e-6;
  - the covariances slid in 64 of 68 receiver-windows;
  - the front end took a median 2.60 ms (p90 2.86) and ONNX inference
    0.21 ms per window.
- **WebGPU** (`webgpu_probe.py`, unchanged). The detector's placement rule
  accepted the session: the GRU, Gemm and ReduceMax ran on WebGPU, and on the
  CPU only operators the rule allows (Concat, Gather, Slice, Mul, Reshape). On the 17 replayed windows' features, GPU and CPU
  logits differed by at most 1.9e-6; a batch-1 call took a median 2.0 ms.
- **Headless `csi-live`** replay of capture C with `pcspec_gru-6s` on the CPU
  backend scored windows near 0 (the capture has no falls) and reported its
  last window as unknown (coverage).
- **Suites.** `uv run pytest` passed (609). The replay test now reads each
  saved input by its own frame count and checks the `pcspec_gru-6s` inputs and
  logits against the bundle. The Rust tests of `radio-signal`,
  `radio-detection`, `radio-transport` and `radio-storage` passed, including
  the ignored checks of every published bundle and normalizer; the PyO3
  crate's test binary still cannot link `libpython3.12` here. Clippy reports
  only the two earlier `chunks_exact` findings in `radio_detection`.

## Fast movement at the live hop

`episodes.py` scores the 6 test segments of `random_activity` (segments 3, 4,
10, 13, 20 and 25 of the random split, which neither bundle trained on) at the
250 ms hop from 6 s into each segment: 1,302 decisions, 5.4 minutes. An
episode is a run of alarmed decisions that no gap above 4 s interrupts; "at
least k" counts the episodes that hold k consecutive alarmed decisions.

| Bundle | Decisions at 0.5 | Episodes | At least 0.5 s | At least 1 s | At least 2 s |
| --- | --- | --- | --- | --- | --- |
| `pcspec_gru-4s` (seed 44) | 16.8 % | 10 | 8 | 7 | 5 |
| `pcspec_gru-6s` (seed 42) | 2.5 % | 9 | 5 | 4 | 1 |

Of the four 6 s seeds, seed 42 raised the most episodes (100 per hour against
66 for the others). The alarms that remain are mostly brief: requiring 1 s of
consecutive alarmed decisions would have left 4 of its 9 episodes, and 2 s 1.
No such debounce exists, and its effect on fall recall and delay was not
measured.

## Random-split scores

Read after the choice, from the run's test predictions at 0.5. The random
split is confounded by the equipment-ordered protocol and the bundle saw
other attempts of every test participant, so these scores show only that it
behaves as trained.

| Test attempts | Attempts (falls) | Attempt AUC | Recall | False-positive rate |
| --- | --- | --- | --- | --- |
| `khaelano` | 46 (18) | 0.974 | 0.94 | 0.07 |
| `akmal` | 45 (17) | 0.994 | 1.00 | 0.21 |
| `rafly` | 46 (17) | 0.923 | 0.88 | 0.17 |
| `arifki` | 45 (17) | 0.868 | 1.00 | 0.36 |

No window of the 5 empty-room test segments (highest 0.023), the 6 standing
test attempts (0.006) or the 3 continuous test recordings (0.032) reached 0.5;
4 of the 108 exported `random_activity` test windows did (highest 0.964).

## Default model

`DEFAULT_MODELS` in `apps/live/detection.py` and the Rust `BackendConfig`
default are now `pcspec_gru-6s`, and `MODELS` lists it instead of
`pcspec_gru-4s`, whose bundle is gone; selecting `pcspec_gru-4s` now fails. The
`--help` example names `pcspec_gru-6s`. Nothing starts a model on its own:
`csi-live` still opens on the live view.

## Limits

- **Recalibrate.** No calibration made for `pcspec_gru-4s` applies.
- **The fast-movement evidence is 5.4 minutes of one person** (`khaelano`, with
  `akmal` and `rafly` on the bed), unannotated and without video.
- **Brief alarms remain** during fast movement (above), and the detector does
  not debounce them.
- **No participant holdout of the 6 s 5× recipe** on `khaelano`, `akmal` or
  `rafly`: `random_activity` holds all three. With `arifki` held out its
  attempt AUC was 0.911 against 0.904 for the 4 s recipe.
- **The real detector has not replayed a participant session** with this
  bundle. Capture C has no falls and lasts ten seconds.
- **Single room** with fixed receiver positions, like every session.
- **WebGPU was checked only on the NVIDIA GPU**, not the laptop's AMD Vega 7;
  `--backend cpu` runs the model in about 2.8 ms per window.
- `01_04`, `01_05` and `01_06` read the published normalizer through the
  manifest, so their next run uses the 6 s normalizer; their saved outputs name
  the earlier bundle.

## Files

| Item | Location |
| --- | --- |
| Published bundle | `artifacts/model/pcspec_gru/` (DVC: `artifacts/model.dvc`) |
| Training and seed choice | `artifacts/notebooks/diagnostics/20261203-pcspec-6s-publish/full_split_runs.py`, `full_split_runs.json`; runs `20261203T152438633379Z`, `…152629950426Z`, `…152752996760Z` and `…152916359530Z` (seeds 42–45) |
| Live checks | `capture_replay.py`, `webgpu_probe.py`, `episodes.py` and their `*_results.txt` in the same folder |
| Earlier bundle | run `20261203T084135416377Z`; the earlier `artifacts/model.dvc` revision |
