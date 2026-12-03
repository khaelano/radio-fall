# Live `pcspec_gru` bundle on nine datasets, 3 December 2026

Follows the [live PC-spectrum report](live-pcspec-2026-11-26.md), which made
`pcspec_gru-4s` selectable in the live detector. Its bundle was trained on
three datasets (`khaelano`, `akmal`, `continuous_non_fall`). Since then
`rafly`, `arifki`, `empty_room` and three standing sessions joined `DATASETS`
([project knowledge](../project-knowledge.md)). This report records the
bundle that replaced it in `artifacts/model/pcspec_gru/`, trained on all nine
datasets with the same recipe and selection rule, and the checks on it. The
same day `pcspec_gru-4s` replaced `tonepool_tcn-4s` as the default model
([below](#default-model)). The front end and the rest of the live code are
unchanged.

## Published model

`artifacts/model/pcspec_gru/` now holds the head (128 KiB) and normalizer of
`03_training` run `20261203T084135416377Z`:

- 4 s windows, burst-centred training positives, model seed 44, the
  `tonepool_tcn` training settings;
- the signed difference of the nine datasets from the `02_preprocess` rerun of
  2 December (commit `b351b3f`) and `export_signed.py`, with the action-cue
  rule for standing windows;
- the seed-42 random attempt split of all nine datasets, no held-out session.

| 4 s windows | Training | Validation | Test |
| --- | --- | --- | --- |
| Falls | 204 | 64 | 146 |
| Non-falls | 3,106 | 988 | 1,151 |

The attempt assignment equals that of run `20261202T105218333817Z` (cue
labels, 2/4/6 s), and so do its test windows and all non-fall windows. Burst
labels removed 14 training and validation fall attempts that had no 4 s window
holding the main burst peak. The new normalizer holds signed-difference
statistics of the nine datasets, so it differs from the earlier bundle's.

Four seeds were trained (`20261203-pcspec-publish/full_split_runs.py`). The
rule, fixed before training, was that of the earlier bundle: publish the lowest
validation balanced log loss at the chosen checkpoint. Test scores were not read
for the choice.

| Model seed | Validation balanced log loss | Epochs |
| --- | --- | --- |
| 42 | 0.1151 | 15 |
| 43 | 0.1347 | 21 |
| 44 | **0.1133** | 19 |
| 45 | 0.1224 | 20 |

The evidence for the recipe on unseen participants is the "with" condition of
the [static-sessions report](static-sessions-2026-12-02.md): trained on every
other dataset, including the static sessions, `pcspec_gru` ranked held-out
`khaelano`, `akmal`, `rafly` and `arifki` attempts at a mean attempt AUC of
0.955, 0.990, 0.893 and 0.938 (five seeds each). The published bundle itself
has seen every participant.

## Checks

On this machine (Intel i7-14700F, RTX 4070 SUPER):

- **Export.** ONNX Runtime logits matched the PyTorch model at batch sizes 1
  and 2 to 1.4e-6, and on the Rust front end's features to 2.4e-6. The
  manifest's `front_end` block is unchanged.
- **Capture replay** (`capture_replay.py`, the 26 November script with the
  `apps/live` module paths). The real detector replayed
  `native-capture-20261112-c` at recording speed on the CPU backend with
  `pcspec_gru-4s` and `tonepool_tcn-4s`:
  - all 26 saved `pcspec_gru` inputs matched the offline chain bit for bit;
  - 24 windows scored and 2 reported coverage, as before;
  - the live logits equalled Python ONNX Runtime on the same features exactly
    and matched the float64 PyTorch checkpoint to 3.1e-6;
  - the covariances slid in 92 of 96 receiver-windows;
  - the front end took a median 2.33 ms (p90 2.40) and ONNX inference
    0.16 ms per window.
- **WebGPU** (`webgpu_probe.py`, outside the detector, ONNX Runtime 1.31.1,
  WebGPU plugin 0.5.0, through Dawn/Vulkan). The detector's placement rule
  accepted the session with the same operator placement as the earlier head.
  On the 24 replayed windows' features, GPU and CPU logits differed by at most
  2.4e-6. A batch-1 call took a median 1.51 ms.
- **Suites.** `uv run pytest` passed (609), including the replay test, which
  checks every live input and the `pcspec_gru-4s` logits against the published
  bundle. The ignored Rust checks of every published bundle and normalizer
  passed. Two other ignored `radio_detection` tests need
  `RADIO_JOURNAL_FIXTURE` and were not run.

## Random-split scores

Read after the choice, from the run's saved test predictions at the
uncalibrated threshold 0.5. The random split is confounded by the
equipment-ordered protocol, and the bundle saw other attempts of every test
participant, so these scores only show that the bundle behaves as trained.

| Test attempts | Attempts (falls) | Attempt AUC | Recall | False-positive rate |
| --- | --- | --- | --- | --- |
| `khaelano` | 46 (17) | 0.980 | 1.00 | 0.17 |
| `akmal` | 45 (17) | 1.000 | 1.00 | 0.25 |
| `rafly` | 46 (18) | 0.907 | 0.89 | 0.25 |
| `arifki` | 46 (17) | 0.895 | 0.88 | 0.34 |

No window of the 6 empty-room test segments (highest 0.018), the 6 standing
test attempts (0.006) or the 3 continuous test recordings (0.072) reached 0.5.

## Default model

`DEFAULT_MODELS` in `apps/live/detection.py` is now `pcspec_gru-4s`, and so is
the Rust `BackendConfig` default, which applies when a configuration names no
models (the `live_detect` example). The **Model** menu marks it as the default,
a GUI replay without `--models` starts with it, and `--help` recommends it.
Nothing starts a model on its own: `csi-live` still opens on the live view.

The reason is the holdouts. `tonepool_tcn-4s` was to stay the default until a
new participant confirmed `pcspec_gru`'s result on the first two sessions
([live PC-spectrum report](live-pcspec-2026-11-26.md)), where its mean attempt
AUC was 0.903 against 0.836. On `rafly`, trained without that participant,
`pcspec_gru` reached 0.897 ([cue-timing report](cue-timing-2026-12-01.md);
only `pcspec_gru` was tested). On `arifki` the 4 s live recipes of
`pcspec_gru`, `tiny_tcn1` and `tonepool_tcn` reached 0.913, 0.66 and 0.58
([`arifki` report](arifki-evaluation-2026-12-02.md)).

A headless `csi-live` replay of capture C with `pcspec_gru-4s` scored 24
windows and reported 2 as unknown, as in the check above (highest score 0.007;
the capture has no falls). After the change `uv run pytest` passed (609;
`test_native_session.py` failed once in a full run under load and passed when
rerun, alone three times and in the full suite), and so did the Rust tests of
every crate except the PyO3 crate, whose test binary could not link
`libpython3.12` on this machine. Clippy still reports the two earlier
`chunks_exact` findings in `radio_detection` (`records.rs`, `sequence.rs`),
not in the changed line.

## Limits

- **Recalibrate.** A calibration file stores each bundle's ONNX and
  normalizer hashes, so `csi-live` refuses any `pcspec_gru-4s` calibration made
  before this change.
- **The real detector has not replayed a participant session** with this
  bundle. The capture has no falls and lasts ten seconds; it checks agreement,
  not accuracy.
- **Moving into position still alarms.** In the static-sessions report, the
  countdown of held-out standing trials alarmed in 38–53 % of two
  participants' trials. The standing data in this bundle hold no countdown.
- **Single room.** Every session used the same room and receiver positions.
- **The default backend is WebGPU, checked only on the NVIDIA GPU.** The
  laptop's AMD Vega 7 and the detector's AMD adapter selection were not
  exercised with this head. Warm-up fails rather than falling back if the GRU
  does not run on WebGPU there; `--backend cpu` runs it in about 2.5 ms per
  window.
- `01_04`, `01_05` and `01_06` read the published normalizer, so their next
  run uses this bundle; their saved outputs name the earlier one.

## Files

| Item | Location |
| --- | --- |
| Published bundle | `artifacts/model/pcspec_gru/` (DVC: `artifacts/model.dvc`) |
| Training and seed choice | `artifacts/notebooks/diagnostics/20261203-pcspec-publish/full_split_runs.py`, `full_split_runs.json`; runs `20261203T083808790390Z`, `…083939181455Z`, `…084135416377Z` and `…084322388687Z` (seeds 42–45) |
| Live checks | `capture_replay.py`, `webgpu_probe.py` and their `*_results.txt` in the same folder |
| Earlier bundle | run `20261126T104817208746Z`; the earlier `artifacts/model.dvc` revision |
