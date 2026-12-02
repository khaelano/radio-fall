# The `arifki` holdout and training with `arifki`, 2 December 2026

The `arifki` session (1 December, `20261201T073526508254Z`) is the fourth
participant session, recorded in the same room with the same receivers and
radio settings as `rafly`. This report asks two questions. How do the
`03_training` models score on `arifki` when it is held out? Does adding
`arifki` to training help on the other session holdouts? It also runs the
WiFall and FallDeFi baselines on the same splits.

In short:

- **`pcspec_gru` transfers to `arifki`.** Trained on `khaelano`, `akmal`,
  `rafly` and the continuous data, it ranked `arifki` attempts at an AUC of
  0.940 at 6 s (five seeds, 0.920–0.952) and caught 93 % of falls at a
  calibrated false-positive rate of 0.23. The published 4 s recipe reached
  0.913 and 88 % at 0.24. With the same amount of training data, `rafly` held
  out gave 0.928.
- **The other models transfer poorly.** The best was `tiny_tcn1` at 6 s
  (0.762), then `tonepool_tcn` at 6 s (0.702). The 4 s live recipes of both
  scored 0.58–0.66. `cnn`, `lstm` and `gru` ranked attempts at 0.41–0.62, and
  `cnn` was below chance at 4 s and 6 s in every seed.
- **Adding `arifki` to training raised `pcspec_gru` on every other holdout.**
  The attempt AUC rose by 0.019 on `khaelano`, 0.040 on `akmal` and 0.043 on
  `rafly`. Of 15 paired seeds, 14 were higher and one was unchanged.
  Calibrated recall rose by 0.04–0.07 at an unchanged false-positive rate.
  `tiny_tcn1` and `tonepool_tcn` gained less and less consistently.
- **The baselines compare only on `khaelano` and `akmal`.** FallDeFi gets no
  trace for an attempt with a 1 s countdown, and every `rafly` and `arifki`
  fall had one. WiFall's activity gate again passed almost no window.
- Nothing was exported or published, and the live detector is unchanged.

## Conditions

- **Data.** The five `DATASETS` of `03_training` from the `02_preprocess`
  rerun of 1 December (commit `799e27f`). `pcspec_gru` reads the signed
  difference from the diagnostic `export_signed.py`; the other models read
  the default log1p squared difference.
- **Split.** The seed-42 random attempt split of `03_training`, computed on
  all five datasets. With `HELD_OUT_SESSION`, every attempt of the held-out
  session is tested, and the other sessions' test attempts join training.
  `continuous_non_fall` keeps its split: 8 recordings for training, 2 for
  validation and 2 for testing, of 12. Model seeds 42–46 change the
  initialisation and batch order; the split stays at seed 42.
- **Folds.** With `arifki` held out, training uses `khaelano`, `akmal`,
  `rafly` and the continuous data. For each of `khaelano`, `akmal` and
  `rafly` held out, "with" trains on the other three participant sessions.
  "Without" drops `arifki`'s attempts after the split, so the other attempts
  keep their assignment and both conditions score the same test windows.
- **Models on `arifki`.** `cnn`, `lstm`, `gru`, `tonepool_tcn`, `tiny_tcn1` and
  `pcspec_gru` at 2, 4 and 6 s with the default cue labels, plus the published
  recipes at 4 s with burst labels (`tonepool_tcn`, `tiny_tcn1`,
  `pcspec_gru`). Burst labels change only the training and validation fall
  windows; test windows are the same. To save time, five models were run in
  seed 42 only, with cue labels: `tonepool`, `tonepool_gem`,
  `tonepool_tcn_center`, `tiny_tcn3` and `tiny_cnn3`. That run was interrupted
  before `tiny_cnn3` at 6 s.
- **Models on the other folds.** The three published recipes only (4 s, burst
  labels).
- **Scores.** As in the [cue-timing report](cue-timing-2026-12-01.md):
  the attempt score is the highest window score, and the action-cue window AUC
  compares windows centred in the action cue. The calibrated rule takes ten
  random non-fall attempts of the held-out session and a 0.2 target, scores
  the other attempts and averages 200 draws. On the continuous test share
  (2 recordings, 297 windows at 4 s, 0.17 h) it counts alarm episodes, merging
  alarmed windows less than 4 s apart. One episode in 0.17 h counts as six per
  hour.
- **Test sets.** 232 attempts with 88 falls for `khaelano`, `rafly` and
  `arifki` (224 and 85 at 6 s), and 231 with 87 for `akmal`.
- **Baselines.** `04_wifall` and `05_falldefi` on the seed-42 split of each
  fold, with validation attempts joining their training, and `06_comparison`
  at attempt level with the any-unit rule
  ([generalization report](generalization-2026-11-22.md)). One run per fold and
  condition.

## Results

### `arifki` held out

| Model | Labels | Window | Attempt AUC (range) | Action-cue window AUC | Calibrated FPR / recall | Idle episodes per hour |
| --- | --- | --- | --- | --- | --- | --- |
| `pcspec_gru` | cue | 6 s | 0.940 (0.920–0.952) | 0.919 | 0.228 / 0.932 | 0.0 |
| `pcspec_gru` | cue | 4 s | 0.915 (0.902–0.925) | 0.858 | 0.242 / 0.868 | 0.0 |
| `pcspec_gru` | burst | 4 s | 0.913 (0.876–0.934) | 0.792 | 0.239 / 0.878 | 0.04 |
| `pcspec_gru` | cue | 2 s | 0.748 (0.733–0.773) | 0.592 | 0.239 / 0.561 | 0.0 |
| `tiny_tcn1` | cue | 6 s | 0.762 (0.739–0.788) | 0.721 | 0.233 / 0.558 | 0.0 |
| `tiny_tcn1` | burst | 4 s | 0.656 (0.618–0.684) | 0.598 | 0.232 / 0.436 | 2.8 |
| `tonepool_tcn` | cue | 6 s | 0.702 (0.658–0.752) | 0.668 | 0.237 / 0.463 | 0.1 |
| `tonepool_tcn` | burst | 4 s | 0.580 (0.568–0.620) | 0.567 | 0.235 / 0.305 | 1.0 |
| `gru` | cue | 6 s | 0.621 (0.560–0.695) | 0.633 | 0.233 / 0.360 | 1.4 |
| `lstm` | cue | 2–6 s | 0.50–0.52 | 0.45–0.51 | 0.22–0.24 / 0.23 | 5.1–59 |
| `cnn` | cue | 2–6 s | 0.41–0.51 | 0.40–0.47 | 0.25–0.26 / 0.16–0.27 | 5.8–5.9 |

Values are means of five seeds. The 2 s window was the weakest for every
model, and `gru` at 2 s and 4 s scored 0.52–0.53. For `pcspec_gru` at 4 s, cue
and burst labels gave the same attempt AUC, but burst labels lowered the
action-cue window AUC from 0.858 to 0.792. `cnn` ranked attempts below chance
at 4 s and 6 s in every seed (at most 0.468 and 0.429). The 6 s `lstm` alarmed
46–78 times per hour on the continuous test share, 8–13 episodes in ten
minutes. At 6 s, `tiny_tcn1` and `tonepool_tcn` stayed nearly quiet.

The `rafly` holdout with `arifki` in training uses the same amount of data:
three participant sessions and the continuous data. There the 4 s burst-label
recipes reached 0.928 (`pcspec_gru`), 0.780 (`tiny_tcn1`) and 0.765
(`tonepool_tcn`). `arifki` is therefore no harder than `rafly` for
`pcspec_gru`, but the two live default-representation models lost 0.12–0.19
on it.

As in `rafly`, timing is confounded with class. All 88 falls and 92 of the
144 non-falls had a 1 s countdown; trials 1–52 had 1.5 s. If a model had
learned the short countdown as a fall cue from `rafly`, the 1 s non-falls
would rank closer to the falls. `pcspec_gru` instead ranked falls above the
1 s non-falls at 0.923–0.945 (mean per configuration) and above the 1.5 s
non-falls at 0.894–0.931. `tiny_tcn1` at 6 s did the reverse (0.745 against
0.793, lower in all five seeds). The 1.5 s trials include the 16 clear-floor
trials and were recorded first, so activity and order are confounded with
timing, and the difference cannot be attributed to the countdown.

### Five models in one seed

In seed 42, `tiny_tcn3` scored 0.532, 0.680 and 0.784 at 2, 4 and 6 s,
against 0.510, 0.674 and 0.768 for `tiny_tcn1` in the same seed. That is
within `tiny_tcn1`'s five-seed range at 6 s (0.739–0.788). `tonepool` and
`tonepool_gem` scored 0.44–0.49 at every length, `tonepool_tcn_center`
0.535, 0.629 and 0.548, and `tiny_cnn3` 0.564 and 0.591 at 2 s and 4 s. None
approached `pcspec_gru`, so dropping them from the five-seed runs does not
change the conclusion. `tiny_tcn3` was tested in one seed only.

### Training with `arifki`

| `pcspec_gru`, 4 s, burst | Without `arifki` | With `arifki` | Paired change (range) | Seeds higher | Calibrated recall | Calibrated FPR |
| --- | --- | --- | --- | --- | --- | --- |
| `khaelano` held out | 0.942 | 0.961 | +0.019 (+0.007 to +0.033) | 5 of 5 | 0.906 → 0.944 | 0.231 → 0.225 |
| `akmal` held out | 0.944 | 0.984 | +0.040 (−0.0004 to +0.103) | 4 of 5 | 0.918 → 0.987 | 0.248 → 0.246 |
| `rafly` held out | 0.885 | 0.928 | +0.043 (+0.036 to +0.048) | 5 of 5 | 0.781 → 0.855 | 0.222 → 0.220 |

Values are attempt AUC means of five seeds. On `akmal`, two weak seeds
without `arifki` carried most of the gain (0.900 → 0.971 and 0.889 → 0.992).
With `arifki` every seed lay within 0.971–0.994; the unchanged seed moved
from 0.9947 to 0.9943. Without `arifki`, the `rafly` holdout uses the same
training sessions as the [cue-timing report](cue-timing-2026-12-01.md) and gave
0.885 (0.869–0.895) against 0.897 there. The test attempts are the same; the
validation attempts differ because adding `arifki` reshuffled the split.

The 4 s live recipes gained less:

| Attempt AUC, without → with (seeds higher) | `khaelano` | `akmal` | `rafly` |
| --- | --- | --- | --- |
| `tiny_tcn1` | 0.824 → 0.830 (2 of 5) | 0.903 → 0.927 (4 of 5) | 0.739 → 0.780 (5 of 5) |
| `tonepool_tcn` | 0.816 → 0.834 (5 of 5) | 0.865 → 0.905 (4 of 5) | 0.752 → 0.765 (4 of 5) |

Their calibrated recall rose by 0.02–0.07 on average, at false-positive rates
that changed by at most 0.008. For `pcspec_gru`, the idle alarm rate fell by
0.9–1.1 episodes per hour on average. That is less than one episode in the
0.17 h test share, so the idle data only rule out large changes.

The "with" condition adds both a new participant and 183 training and 43
validation attempts (with 4 s windows), so these results cannot separate the value of a new
person from the value of more data.

### Baselines

On the seed-42 split, at attempt level and each approach's own operating
point (no calibration):

| Held out | Approach | Without `arifki`: balanced accuracy / recall / FPR | With `arifki` |
| --- | --- | --- | --- |
| `khaelano` | FallDeFi (213 of 234 attempts scored) | 0.726 / 0.803 / 0.350 | 0.695 / 0.697 / 0.307 |
| `khaelano` | `pcspec_gru`, threshold 0.5 | 0.845 / 0.943 / 0.253 | 0.897 / 0.932 / 0.137 |
| `akmal` | FallDeFi (184 of 233 attempts scored) | 0.791 / 0.909 / 0.327 | 0.724 / 0.831 / 0.383 |
| `akmal` | `pcspec_gru`, threshold 0.5 | 0.682 / 1.000 / 0.637 | 0.853 / 1.000 / 0.295 |

Attempt counts are those of `06_comparison`. WiFall reached a balanced
accuracy of 0.46–0.50 with recall at most 0.06 in every comparison, as its gate
passed almost no window, as [before](generalization-2026-11-22.md). FallDeFi
scored lower with `arifki`, but that does not measure the session's value:
`arifki` gave it 56 training traces, only 5 of them falls.

FallDeFi cannot be scored on `rafly` or `arifki`. Its trace is the action cue
plus 1 s on each side. With a 1 s countdown, the lead-in starts at the
countdown cue, before the attempt's first packet, so the trace lies outside
the recorded epoch and is dropped:

| Countdown | `rafly`: traces kept | `arifki`: traces kept |
| --- | --- | --- |
| 1 s, falls | 0 of 88 | 5 of 88 |
| 1 s, non-falls | 0 of 43 | 1 of 92 |
| 1.5–5 s, non-falls | 97 of 101 | 50 of 52 |

The `rafly` FallDeFi run therefore stopped with only non-falls in the test
share. On `arifki` it scored 58 of 234 attempts with 5 falls, which is not
reported as a result. The [cue-timing report](cue-timing-2026-12-01.md) noted
that a 1 s countdown leaves the baselines no resting segment; this shows it
also removes FallDeFi's traces. A shorter lead-in for those sessions would
change the baseline's trace definition and was not tried.

## Limits

- One split (seed 42); the model seeds vary initialisation and batch order
  only. Each holdout is one participant on one day, in the same room.
- In `rafly` and `arifki`, every fall had a 1 s countdown. The per-timing
  check gives no sign that `pcspec_gru` relies on it, but activity and
  recording order confound that check.
- The continuous test share is ten minutes of one day.
- The baselines ran once, on two folds.
- The published bundles predate `rafly` and `arifki` and were not scored on
  `arifki`. No model was exported or published.

## Reproduction

The harness is in the Git-ignored
`artifacts/notebooks/diagnostics/20261201-arifki-evaluation/`. `runs.py plan
evaluation` trains patched in-memory copies of `03_training` (80 runs, about
3.6 h on the RTX 4070 SUPER), and `runs.py baselines` runs `04_wifall`,
`05_falldefi` and `06_comparison` on each fold's seed-42 split. `start.sh`
starts both in a tmux session. `runs.json` maps each run key to its folder.
The training runs are in the harness's `runs/` directory, outside
`artifacts/notebooks/03_training/`, so that 04–06 do not select them; the
baseline runs are in the usual `artifacts/notebooks/04_wifall/`,
`05_falldefi/` and `06_comparison/`. `score.py` writes `scores.csv`, and
`summary.py` prints the tables (`summary_results.txt`).

The runs used the committed notebooks and code at `e0e7019`, except for an
uncommitted change to batch assembly in `device_cache.py` and the training
loop. For the 15 seed-42 sequence models on `arifki`, its predictions were
bitwise identical to the committed code. It gave no speed-up and was
reverted.
