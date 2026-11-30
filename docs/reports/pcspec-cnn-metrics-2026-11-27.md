# Threshold metrics of `pcspec_gru` and the 4 s CNN, 27 November 2026

This report scores `pcspec_gru-4s` and the earlier live default `cnn-4s` with
accuracy, precision, recall, F1 and confusion matrices at the bundles' declared
threshold of 0.5. It re-scores saved test predictions; no model was trained.

In short:

- **Held-out sessions.** Pooled over both held-out sessions, the CNN reached
  attempt F1 0.39 (balanced accuracy 0.42); on `khaelano` it predicted a fall
  for every posture transition. `pcspec_gru` reached attempt F1 0.74 (balanced
  accuracy 0.79), and 0.67–0.74 over its four seeds.
- **The fixed threshold.** `pcspec_gru`'s error changes with the person: on
  `akmal` it caught all 87 falls and flagged 61 of 144 transitions; on
  `khaelano` it flagged 6 transitions and caught 54 of 88 falls.
- **Random split.** On the published bundles' confounded test attempts, the
  CNN scored higher (attempt F1 0.85 against 0.81). That lead does not survive
  a new session.

## Conditions

- **Notebook:** `notebooks/latest/06_01_pcspec_cnn_metrics.ipynb`. It reads
  each run's `*-test-predictions.parquet` and asserts that the compared runs
  scored the same windows with the same targets.
- **Models.** CNN (4 s): `log1p` of the squared amplitude difference, cue-label
  training positives, model seed 42. `pcspec_gru` (4 s): signed difference,
  principal-component spectrum front end and GRU, burst-label positives.
- **Held-out sessions** (main result). The plain holdouts: each participant
  session is tested by a model trained without it, and `continuous_non_fall`
  keeps its own split.
  - `akmal`: 87 falls and 144 posture transitions (1,055 windows, 167 fall).
  - `khaelano`: 88 falls and 144 transitions (1,061 windows, 201 fall).
  - Runs: CNN `20261122T142645580923Z` (test `akmal`) and
    `20261122T144153598173Z` (test `khaelano`), seed 42 only. `pcspec_gru`
    seed 42 `20261126T015943831550Z` and `20261126T020154144776Z`; seeds 43–45
    as listed in `diagnostics/20261126-pc-spectrum/pcspec_runs.json`.
  - "Pooled" adds the two sessions' confusion matrices.
- **Random split** (published bundles). Runs `20261122T123844906038Z` (CNN,
  seed 42) and `20261126T104817208746Z` (`pcspec_gru`, seed 45), on the 93
  cued test attempts of the shared seed-42 attempt split (36 falls; 428
  windows, 77 fall). The split is confounded by the equipment-ordered protocol
  ([generalization report](generalization-2026-11-22.md)).
- **Scoring.** 4 s windows every 2 s, as saved by training. A window is
  predicted a fall at probability ≥ 0.5, without calibration. Fall windows are
  those centred in a fall's action cue; every window of a transition is a
  non-fall window. An attempt is predicted a fall when any of its windows is.
  The metrics count the participant sessions' windows and attempts. Fall is
  the positive class. Every confusion matrix was checked against
  `binary_metrics`.

## Held-out sessions

Attempts, seed 42 for both models:

| Model | Test | TN | FP | FN | TP | Accuracy | Precision | Recall | F1 | Balanced accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CNN | `akmal` | 96 | 48 | 58 | 29 | 0.541 | 0.377 | 0.333 | 0.354 | 0.500 |
| CNN | `khaelano` | 0 | 144 | 27 | 61 | 0.263 | 0.298 | 0.693 | 0.416 | 0.347 |
| CNN | pooled | 96 | 192 | 85 | 90 | 0.402 | 0.319 | 0.514 | 0.394 | 0.424 |
| `pcspec_gru` | `akmal` | 83 | 61 | 0 | 87 | 0.736 | 0.588 | 1.000 | 0.740 | 0.788 |
| `pcspec_gru` | `khaelano` | 138 | 6 | 34 | 54 | 0.828 | 0.900 | 0.614 | 0.730 | 0.786 |
| `pcspec_gru` | pooled | 221 | 67 | 34 | 141 | 0.782 | 0.678 | 0.806 | 0.736 | 0.787 |

Windows, seed 42 for both models:

| Model | Test | TN | FP | FN | TP | Accuracy | Precision | Recall | F1 | Balanced accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CNN | `akmal` | 794 | 94 | 127 | 40 | 0.791 | 0.299 | 0.240 | 0.266 | 0.567 |
| CNN | `khaelano` | 35 | 825 | 105 | 96 | 0.123 | 0.104 | 0.478 | 0.171 | 0.259 |
| CNN | pooled | 829 | 919 | 232 | 136 | 0.456 | 0.129 | 0.370 | 0.191 | 0.422 |
| `pcspec_gru` | `akmal` | 771 | 117 | 26 | 141 | 0.864 | 0.547 | 0.844 | 0.664 | 0.856 |
| `pcspec_gru` | `khaelano` | 853 | 7 | 117 | 84 | 0.883 | 0.923 | 0.418 | 0.575 | 0.705 |
| `pcspec_gru` | pooled | 1624 | 124 | 143 | 225 | 0.874 | 0.645 | 0.611 | 0.628 | 0.770 |

`pcspec_gru` over seeds 42–45 (mean, range):

| Unit | Test | Accuracy | Precision | Recall | F1 | Balanced accuracy |
| --- | --- | --- | --- | --- | --- | --- |
| Attempt | `akmal` | 0.683 (0.632–0.736) | 0.545 (0.506–0.588) | 1.000 (1.000–1.000) | 0.705 (0.672–0.740) | 0.746 (0.705–0.788) |
| Attempt | `khaelano` | 0.817 (0.793–0.836) | 0.927 (0.900–0.955) | 0.562 (0.477–0.614) | 0.698 (0.636–0.740) | 0.767 (0.732–0.793) |
| Attempt | pooled | 0.750 (0.721–0.782) | 0.639 (0.603–0.678) | 0.780 (0.737–0.806) | 0.702 (0.674–0.736) | 0.756 (0.731–0.787) |
| Window | pooled | 0.857 (0.843–0.874) | 0.590 (0.550–0.645) | 0.579 (0.524–0.611) | 0.584 (0.537–0.628) | 0.747 (0.717–0.770) |

- **The CNN does not transfer.** Its pooled attempt balanced accuracy is 0.42,
  and on `khaelano` its false-positive rate is 1.00. This agrees with the
  near-chance cross-session results of the generalization report.
- **`pcspec_gru` transfers, but one threshold does not fit both people.** Its
  scores run higher on `akmal` than on `khaelano`. At 0.5 it over-alarms on
  one and misses falls on the other. A ten-movement calibration held the
  false-positive rate near 0.2 in both directions
  ([evaluation report](pcspec-gru-evaluation-2026-11-26.md)).
- **Seed 42 flatters `pcspec_gru` slightly.** It is the best of its four seeds
  on pooled attempt F1 and balanced accuracy. Its weakest seed (pooled attempt
  F1 0.674) still far exceeds the CNN (0.394).
- **Accuracy misleads at the window level.** About 84 % of `akmal`'s windows
  are non-falls, so the CNN's window accuracy there is 0.79 while its F1 is
  0.27.
- **Continuous data.** Neither model predicted a fall in any of the 297 test
  windows of the continuous hour, in either held-out session.

## Random split (published bundles)

| Model | Unit | TN | FP | FN | TP | Accuracy | Precision | Recall | F1 | Balanced accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| CNN | Attempt | 50 | 7 | 4 | 32 | 0.882 | 0.821 | 0.889 | 0.853 | 0.883 |
| `pcspec_gru` | Attempt | 43 | 14 | 2 | 34 | 0.828 | 0.708 | 0.944 | 0.810 | 0.849 |
| CNN | Window | 340 | 11 | 15 | 62 | 0.939 | 0.849 | 0.805 | 0.827 | 0.887 |
| `pcspec_gru` | Window | 334 | 17 | 21 | 56 | 0.911 | 0.767 | 0.727 | 0.747 | 0.839 |

On attempts recorded in the same sessions as its training data, the CNN scores
higher than `pcspec_gru`. On new sessions it falls to chance. Its random-split
score therefore reflects session-specific regularities, as the generalization
report found for the default input, not the ability to detect falls.

## Limits

- Two participant sessions in one room, with every fall recorded after every
  non-fall, on the mattress.
- One CNN seed per holdout. `pcspec_gru`'s matched seed is its best of four.
- An uncalibrated threshold. The live detector calibrates each model per
  installation; calibrated rates exist for `pcspec_gru` but were not computed
  for the CNN.
- Offline windows every 2 s, with fall windows only centred in the action cue.
  This is not the live detector's 250 ms hop with its coverage gate.
- The models differ in input, network and training labels. The comparison
  covers the two models as trained, not their architectures alone.

## Files

| Item | Location |
| --- | --- |
| Notebook | `notebooks/latest/06_01_pcspec_cnn_metrics.ipynb` |
| Tables and confusion-matrix figures (Git-ignored, regenerated by the notebook) | `docs/figures/evaluation/` |
| Predictions | `artifacts/notebooks/03_training/<run>/full/4s/<model>/` |
