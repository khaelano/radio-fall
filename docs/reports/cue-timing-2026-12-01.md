# Cue timing of the 30 November session, 1 December 2026

The `rafly` session (30 November, `20261130T113448134833Z`) was not recorded
with the protocol's single timing. Countdown and recovery were shortened during
the session, and every fall was recorded with a 1 s countdown and a 3 s
recovery, while the earlier sessions used 5 s and 5 s throughout. This report
asks two questions: does the shorter timing change how the models score, and
would cutting the earlier sessions to the same timing help?

In short:

- **The timing did not hurt `pcspec_gru`.** Trained on `khaelano`, `akmal` and
  the continuous data with full attempts, it ranked `rafly` attempts at an AUC
  of 0.897 (five seeds, 0.893–0.908) and caught 80 % of falls at a calibrated
  false-positive rate of 0.22. The earlier session holdouts gave a mean of
  0.903 and 73–90 % recall at 0.20–0.21, with less training data.
- **Cutting the earlier sessions to 1 s / 3 s did not help detection.** It
  raised the action-cue window AUC on `rafly` from 0.819 to 0.840 (higher in
  all five seeds) but left the attempt AUC (0.897), the calibrated rates and
  the idle alarms unchanged, while removing half of the non-fall training
  windows.
- **Short windows are affected by the label rule.** With a 1 s countdown, a 2 s
  window centred on the action cue counts as a fall before the movement starts.
  On `akmal` this lowered the action-cue window AUC of models trained on full
  attempts from about 0.87 to 0.78. At 4 s and 6 s nothing changed.
- **Decision:** the earlier sessions keep their full attempts, and `rafly`
  joined `DATASETS` in `02_preprocess` and `03_training` as recorded.

## The session

Of 249 attempts, 232 were accepted: 88 falls and 144 non-falls. The timing
(countdown/recovery in seconds) followed the protocol's equipment stages:

| Timing | Accepted attempts | Activities |
| --- | --- | --- |
| 5/5 | 16 | clear floor: walk to stand, stand to walk |
| 3/5 | 85 | chair transitions |
| 1/3 | 43 + 88 falls | the remaining chair transitions; every fall |

Timing is therefore confounded with class within the session, and the 1/3
chair trials were recorded after the 3/5 ones. The action cue ends when the
operator confirms the action; its median was 3.60 s in `rafly`, against 4.60 s
(`khaelano`) and 4.84 s (`akmal`). This measures the confirmation, not the
movement. The time between attempts did not shrink (median 6.8–8.6 s per
timing, against 6.9–8.8 s before), so participants still had time to reset
before each countdown. The main-burst detector found a burst in all 88 falls
despite the 1 s of preparation it uses as floor, and receiver coverage matched
the other sessions (median 0.81 per receiver).

## How timing enters the pipeline

- **Windows.** `02_preprocess` keeps every complete window of a non-fall
  attempt as a negative, including its still countdown and recovery, and keeps
  a fall window only when its centre lies in the action cue. A 1/3 attempt
  spans about 7.6 s instead of about 14.7 s, so it yields fewer negatives (4 s
  windows in `rafly`: 2.4 per 1/3 non-fall against 4.3 per 3/5 non-fall) and
  almost no windows without motion.
- **Baselines.** FallDeFi drops resting segments under 1 s, and a 1 s countdown
  cut to the attempt's first packet is just shorter. WiFall needs a whole 2 s
  window inside the countdown. Neither baseline gets resting data from a 1 s
  countdown.
- **The 2 s edge.** The window grid starts at the segment's first sample, at
  the countdown cue. With a 1 s countdown, the 2 s window from 1 s before to
  1 s after the action cue has its centre on the cue. Whether it counts as a
  fall depends on whether the first sample lands a few milliseconds before or
  after the cue.

## Emulating 1 s / 3 s on the earlier sessions

For each attempt of `khaelano` and `akmal`, the window grid was rebuilt from
the first sample at or after the action cue minus 1 s, and windows had to end
by the recovery cue plus 3 s. Labels and rows follow `02_preprocess`; the
exported signals cover whole segments, so the new windows read the same files.
Run with each attempt's own bounds, the same code reproduced every exported
window of both sessions; the only extra rows (21 and 24) were windows at
sample 0 that start under 200 ms before the countdown cue, because the exports
predate the format-3 migration and used a slightly later start bound.

Filtering the existing grid instead is not equivalent: that grid starts 5 s
before the action cue, and at 6 s it left 15 of 67 training falls on `akmal`.
The rebuilt grid kept a window for every fall at 2, 4 and 6 s. On `akmal` (4 s)
it kept 456 of 888 non-fall windows and 165 of 167 fall windows.

This emulates the window bounds only. A participant who has stood still for
4 s of a 5 s countdown is not one who was warned 1 s earlier, and the faster
confirmation is not reproduced.

## Conditions

- **Sample tests.** `akmal` only, the seed-42 random attempt split of
  `03_training` (47 test attempts, 18 falls). Both trainings predict the same
  test windows: the exported grid ("full") and the rebuilt grid of the test
  attempts ("1/3"). `tiny_tcn1` and `tonepool_tcn` used the default input and
  cue labels at 2, 4 and 6 s. `pcspec_gru` used its published settings: signed
  difference, burst labels, 4 s.
- **Holdout.** `pcspec_gru` with its published settings, trained on `khaelano`,
  `akmal` and the continuous data's training share; tested on all 232 `rafly`
  attempts as recorded, plus the continuous data's test share (2 of 12 five-
  minute recordings, 297 windows, 0.17 h). With cropping, the burst rule was
  applied to the rebuilt training windows as well; one `akmal` fall lost its
  only burst-centred window.
- **Scores.** Model seeds 42–46. Attempt score is the highest window score.
  Calibration uses ten random non-fall attempts of the test session and a 0.2
  target, 200 draws, as in the [evaluation](pcspec-gru-evaluation-2026-11-26.md).
  Idle episodes merge alarmed windows less than 4 s apart.

## Results

### Holdout on `rafly`

| `pcspec_gru`, mean of 5 seeds | Full attempts | Cut to 1/3 |
| --- | --- | --- |
| Attempt AUC | 0.897 | 0.897 |
| Action-cue window AUC | 0.819 | 0.840 |
| Window AUC | 0.899 | 0.910 |
| Calibrated false-positive rate / recall | 0.218 / 0.797 | 0.224 / 0.800 |
| Idle windows at or above the calibrated threshold | 0.5 % | 0.5 % |
| Idle alarm episodes per hour | 5.7 | 5.9 |

Paired per seed, cropping changed the attempt AUC by −0.017 to +0.015 and
calibrated recall by −0.019 to +0.013; the action-cue window AUC rose by
0.008–0.038. One idle episode in 0.17 h counts as about six per hour, so the
idle rows only rule out large changes.

Per timing, with full attempts, falls ranked above 1/3 non-falls at an attempt
AUC of 0.880, above 3/5 non-falls at 0.907 and above 5/5 non-falls at 0.889.
The calibrated false-positive rates were 0.252, 0.196 and 0.242 on 43, 85 and
16 attempts. The gaps are one to three attempts, and the 1/3 chair trials were
recorded later than the 3/5 ones, so they cannot be attributed to timing.

### Sample session

Models trained on full attempts, scored on the exported windows and then on
the 1/3 windows (mean of 5 seeds):

| Model, window | Action-cue window AUC | Attempt AUC |
| --- | --- | --- |
| `tiny_tcn1`, 2 s | 0.868 → 0.780 | 0.856 → 0.875 |
| `tiny_tcn1`, 4 s | 0.945 → 0.943 | 0.922 → 0.938 |
| `tiny_tcn1`, 6 s | 0.944 → 0.951 | 0.941 → 0.941 |
| `tonepool_tcn`, 2 s | 0.869 → 0.782 | 0.865 → 0.882 |
| `tonepool_tcn`, 4 s | 0.941 → 0.942 | 0.931 → 0.946 |
| `tonepool_tcn`, 6 s | 0.938 → 0.939 | 0.938 → 0.920 |
| `pcspec_gru`, 4 s | 0.978 → 0.978 | 0.983 → 0.989 |

The 2 s drop comes from the edge window: the rebuilt grid placed one window per
test fall with its centre within 0.25 s of the action cue (18 per run, against
2 in the exported grid), and `tiny_tcn1` scored them 0.32 on average against
0.75–0.77 for the later fall windows.

Training on 1/3 windows instead of full attempts, on the same test windows,
changed the attempt AUC by −0.022 to +0.036 on average per model and window
length, within the seed spread (up to 0.05). For `pcspec_gru` the action-cue
window AUC rose by 0.006–0.007 and the attempt AUC did not change (−0.001).
These scores are near the ceiling of a random split within one session, which
is [confounded](generalization-2026-11-22.md) by the equipment-ordered
protocol; they bound large effects only.

## Training with `rafly`

After `rafly` joined `DATASETS`, `02_preprocess` was rerun on all four
datasets from the format-3 archives. The rebuilt window indices of `khaelano`,
`akmal` and the continuous data equal the previous exports at every window
length, and the published `pcspec_gru-4s` scored the 234 test windows shared
with its own run within 1.2e-7 of its saved predictions, so the signals did
not change.

`pcspec_gru` was then trained with the published recipe on the seed-42 random
attempt split of the four datasets, with and without `rafly`'s 138 training
and 47 validation attempts (seeds 42–46). Both conditions score the same test
windows: 46 `rafly` attempts (17 falls), 48 `khaelano`, 46 `akmal` and two
continuous recordings. Adding `rafly` reshuffled the split, and the published
model trained or validated on 77 of the 94 test attempts of the earlier
sessions, so it is scored on `rafly` only.

| Mean of 5 seeds | Without `rafly` | With `rafly` | Published (one run) |
| --- | --- | --- | --- |
| `rafly` attempt AUC | 0.857 | 0.929 | 0.880 |
| `rafly` calibrated false-positive rate / recall | 0.216 / 0.728 | 0.214 / 0.893 | 0.201 / 0.747 |
| `khaelano` attempt AUC | 0.910 | 0.948 | — |
| `akmal` attempt AUC | 0.942 | 0.980 | — |
| Idle windows at or above 0.5 | 0.9 % | 0.9 % | — |

Paired per seed, the `rafly` attempt AUC rose by 0.05–0.12 in four seeds and
fell by 0.006 in one; `khaelano` rose in all five (0.017–0.072) and `akmal` in
four, by up to 0.105. The gain mixes more training data with a new
participant, and these random-split scores are optimistic in absolute terms.

The candidate for publication is seed 45 with `rafly`
(`03_training/20261130T182329181419Z`), identical to that evaluation run. On
the `rafly` test attempts it reached an attempt AUC of 0.951 and recall 0.92 at
a calibrated false-positive rate of 0.22. Its ONNX head matched PyTorch within
1.4e-6, also on the Rust front end's features. It was exported to the run's
`not-published/` directory; `artifacts/model/pcspec_gru` is unchanged.

## Limits

- One new participant and day. Every `rafly` fall used 1/3, so timing and
  participant effects cannot be separated for falls.
- The idle test share is 10 minutes of one day.
- The emulation reproduces window bounds, not behaviour under a short warning.
- Nothing in the live detector changed. The published models do not include
  `rafly`.

## Reproduction

The harness is in the Git-ignored
`artifacts/notebooks/diagnostics/20261130-attempt-context/`:
`cues.py` and `regrid.py` build the rebuilt windows with their checks,
`export_rafly.py` exports `rafly` through a copy of `02_preprocess` and the
signed-difference script, `context_runs.py [energy|pcspec|rafly]` trains
patched copies of `03_training`, and `compare_context.py` and
`compare_rafly.py` score them (`compare_results*.txt`,
`compare_rafly_results.txt`). The training runs are in its `training/`
directory, outside `artifacts/notebooks/03_training/`, so that 04–06 do not
select them. The training comparison is in
`artifacts/notebooks/diagnostics/20261201-rafly-training/`
(`rafly_training.py evaluate|candidate`, `compare_training.py`,
`compare_training_results.txt`).
