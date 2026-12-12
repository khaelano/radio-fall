# Leave-one-subject-out results, 13 December 2026

Offline part of the [thesis evaluation](../thesis-evaluation.md): CSI
spectrum models against camera pose models. Attempts are decided at a fixed
threshold of 0.5 on their highest window. Each configuration was tuned per
round (20 configurations, seed 42) and trained with seeds 42–46. Rates are means over
seeds per subject, then mean ± sample SD over subjects (CSI 4, camera 3).

Runs: CSI `artifacts/notebooks/thesis_csi/loso-20261212` (900 trainings), camera
`artifacts/notebooks/04_camera_pose/20261212T170457688295Z` (without the ten
`arifki` falls that have no video), tables and confusion matrices
`artifacts/notebooks/thesis_csi/aggregate-20261213`. No rate was undefined.

## CSI

| Model | Window | Accuracy | Precision | Recall | Specificity | F1 |
| --- | --- | --- | --- | --- | --- | --- |
| `pcspec_gru` | 2 s | 0.645 ± 0.073 | 0.522 ± 0.056 | 0.948 ± 0.050 | 0.467 ± 0.121 | 0.668 ± 0.048 |
| `pcspec_gru` | 4 s | 0.768 ± 0.074 | 0.643 ± 0.088 | 0.941 ± 0.064 | 0.666 ± 0.142 | 0.756 ± 0.050 |
| **`pcspec_gru`** | **6 s** | 0.838 ± 0.048 | 0.744 ± 0.090 | 0.903 ± 0.106 | 0.798 ± 0.115 | 0.806 ± 0.039 |
| `pcspec_lstm` | 2 s | 0.677 ± 0.090 | 0.550 ± 0.074 | 0.933 ± 0.067 | 0.527 ± 0.161 | 0.686 ± 0.056 |
| `pcspec_lstm` | 4 s | 0.788 ± 0.041 | 0.659 ± 0.054 | 0.923 ± 0.080 | 0.708 ± 0.086 | 0.764 ± 0.032 |
| `pcspec_lstm` | 6 s | 0.832 ± 0.072 | 0.736 ± 0.104 | 0.908 ± 0.087 | 0.787 ± 0.139 | 0.805 ± 0.059 |
| `pctcn` | 2 s | 0.643 ± 0.057 | 0.517 ± 0.043 | 0.935 ± 0.079 | 0.472 ± 0.117 | 0.661 ± 0.031 |
| `pctcn` | 4 s | 0.780 ± 0.057 | 0.647 ± 0.061 | 0.938 ± 0.054 | 0.687 ± 0.090 | 0.762 ± 0.046 |
| `pctcn` | 6 s | 0.832 ± 0.034 | 0.732 ± 0.070 | 0.893 ± 0.108 | 0.795 ± 0.093 | 0.797 ± 0.032 |

Selected: `pcspec_gru` at 6 s, with two wins (accuracy, precision); `pcspec_gru`
at 2 s has the highest recall. Its summed confusion matrix over 942 attempts is
TP 314.0, FN 34.0, FP 118.0, TN 476.0. Window length separates the results
more than the network: the three 6 s models lie within 0.006 in accuracy.

| Held out (`pcspec_gru`, 6 s) | Accuracy | Precision | Recall | Specificity |
| --- | --- | --- | --- | --- |
| `akmal` | 0.855 | 0.718 | 0.998 | 0.774 |
| `khaelano` | 0.880 | 0.810 | 0.884 | 0.878 |
| `rafly` | 0.846 | 0.821 | 0.761 | 0.895 |
| `arifki` | 0.769 | 0.628 | 0.969 | 0.646 |

## Camera

| Model | Window | Accuracy | Precision | Recall | Specificity | F1 |
| --- | --- | --- | --- | --- | --- | --- |
| `pose_gru` | 2 s | 0.838 ± 0.119 | 0.721 ± 0.137 | 0.986 ± 0.023 | 0.750 ± 0.179 | 0.828 ± 0.103 |
| `pose_gru` | 4 s | 0.903 ± 0.121 | 0.848 ± 0.191 | 0.973 ± 0.026 | 0.861 ± 0.192 | 0.897 ± 0.119 |
| `pose_gru` | 6 s | 0.906 ± 0.147 | 0.861 ± 0.231 | 0.983 ± 0.020 | 0.858 ± 0.239 | 0.905 ± 0.143 |
| `pose_lstm` | 2 s | 0.831 ± 0.127 | 0.721 ± 0.151 | 0.990 ± 0.013 | 0.735 ± 0.199 | 0.826 ± 0.109 |
| `pose_lstm` | 4 s | 0.907 ± 0.131 | 0.853 ± 0.209 | 0.984 ± 0.020 | 0.861 ± 0.214 | 0.903 ± 0.128 |
| `pose_lstm` | 6 s | 0.911 ± 0.129 | 0.864 ± 0.209 | 0.982 ± 0.022 | 0.868 ± 0.212 | 0.908 ± 0.126 |
| `pose_tcn` | 2 s | 0.818 ± 0.204 | 0.731 ± 0.227 | 0.987 ± 0.015 | 0.716 ± 0.321 | 0.826 ± 0.164 |
| `pose_tcn` | 4 s | 0.894 ± 0.140 | 0.833 ± 0.209 | 0.980 ± 0.019 | 0.842 ± 0.223 | 0.890 ± 0.134 |
| **`pose_tcn`** | **6 s** | 0.912 ± 0.137 | 0.869 ± 0.222 | 0.975 ± 0.023 | 0.873 ± 0.217 | 0.908 ± 0.137 |

Selected: `pose_tcn` at 6 s, with two wins (accuracy, precision), by 0.0005 in
accuracy over `pose_lstm` at 6 s. Its errors concentrate in the `khaelano`
round (accuracy 0.754, specificity 0.622); accuracy is 0.982 on `rafly` and
0.999 on `arifki`.

## Same subjects and attempts

The two tables above cover different test attempts. On the 677 attempts both
selected models tested (`khaelano`, `rafly`, `arifki`):

| System | Accuracy | Precision | Recall | Specificity | F1 |
| --- | --- | --- | --- | --- | --- |
| Camera, `pose_tcn` 6 s | 0.912 ± 0.137 | 0.869 ± 0.222 | 0.975 ± 0.023 | 0.873 ± 0.217 | 0.908 ± 0.137 |
| CSI, `pcspec_gru` 6 s | 0.825 ± 0.061 | 0.743 ± 0.126 | 0.870 ± 0.103 | 0.802 ± 0.135 | 0.789 ± 0.053 |

On `khaelano` the order reverses: CSI reached accuracy 0.880 and the camera 0.754.

## Errors per activity (selected models)

| Activity | CSI errors / attempts | Camera errors / attempts |
| --- | --- | --- |
| `walk_to_stand` | 14.6 / 32 (46 %) | 4.0 / 24 (17 %) |
| `walk_to_sit` | 28.4 / 128 (22 %) | 15.0 / 96 (16 %) |
| `sit_to_walk` | 27.2 / 125 (22 %) | 15.0 / 93 (16 %) |
| `stand_to_sit` | 23.6 / 128 (18 %) | 10.2 / 96 (11 %) |
| `sit_to_stand` | 20.6 / 126 (16 %) | 8.8 / 94 (9 %) |
| `stand_to_walk` | 3.6 / 31 (12 %) | 1.8 / 23 (8 %) |
| `stand` | 0 / 24 (0 %) | no video |
| `sit_to_fall` | 19.2 / 94 (20 %) | 1.8 / 70 (3 %) |
| `walk_to_fall` | 8.4 / 127 (7 %) | 2.6 / 91 (3 %) |
| `stand_to_fall` | 6.4 / 127 (5 %) | 2.2 / 90 (2 %) |

## Final models

Both were tuned and trained on every attempt of their datasets (about 80:20
training to validation) and exported to `artifacts/model/`:

- `pcspec_gru-6s` (run `thesis_csi/final-20261213`): learning rate 0.00164,
  hidden 128, dropout 0.222. It replaces the bundle of 3 December and, unlike it,
  never saw `random_activity`. A replayed capture ran through `csi-live`.
- `camera/pose_tcn-6s`: learning rate 0.00154, 128 channels, dropout 0.144. On
  40 s of recorded video each window was published about 0.3 s after its end.
  A window with frames but nobody visible scored 0.08.

## Limits

- Three or four subjects: the spread between subjects is larger than the
  differences between models of one window length, so these do not show that one
  network is better.
- The camera was trained on two subjects per round, the CSI on three plus
  standing and empty-room data.
- The validation loss of the final models comes from sessions they were
  trained on and does not estimate performance on a new subject.
- All sessions come from one room; the live test on a new subject is pending.
