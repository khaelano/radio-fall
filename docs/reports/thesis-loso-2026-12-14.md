# Leave-one-subject-out results, 14 December 2026

Offline part of the [thesis evaluation](../thesis-evaluation.md): CSI
spectrum models against camera pose models. It replaces the camera half of the
[13 December record](thesis-loso-2026-12-13.md): the camera's pose estimator is
now YOLO11n-pose instead of YOLO11x-pose, so that the camera detector runs on
the live-test laptop's CPU (about 34 ms a frame at 640 px on a Ryzen 7 PRO
4750U, against 370 ms for YOLO11x-pose). The CSI runs are unchanged.

Attempts are decided at a fixed threshold of 0.5 on their highest window. Each
configuration was tuned per round (20 configurations, seed 42) and trained with
seeds 42–46. Rates are means over seeds per subject, then mean ± sample SD over
subjects (CSI 4, camera 3).

Runs: CSI `artifacts/notebooks/thesis_csi/loso-20261212` (900 trainings), camera
`artifacts/notebooks/04_camera_pose/20261214T050949117656Z` (675 trainings,
without the ten `arifki` falls that have no video), tables, confusion matrices
and the report analysis `artifacts/notebooks/thesis_csi/aggregate-20261214-yolo11n`.
The YOLO11x-pose poses are kept in `data/processed/camera_pose-yolo11x-20261212`.
No rate was undefined.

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
| `pose_gru` | 2 s | 0.801 ± 0.204 | 0.713 ± 0.219 | 0.991 ± 0.002 | 0.686 ± 0.330 | 0.814 ± 0.157 |
| `pose_gru` | 4 s | 0.856 ± 0.167 | 0.794 ± 0.227 | 0.962 ± 0.012 | 0.792 ± 0.275 | 0.855 ± 0.145 |
| `pose_gru` | 6 s | 0.865 ± 0.103 | 0.810 ± 0.178 | 0.909 ± 0.039 | 0.837 ± 0.186 | 0.845 ± 0.091 |
| `pose_lstm` | 2 s | 0.827 ± 0.164 | 0.727 ± 0.185 | 0.997 ± 0.003 | 0.725 ± 0.266 | 0.829 ± 0.132 |
| `pose_lstm` | 4 s | 0.874 ± 0.145 | 0.814 ± 0.215 | 0.953 ± 0.003 | 0.825 ± 0.232 | 0.866 ± 0.135 |
| **`pose_lstm`** | **6 s** | 0.882 ± 0.102 | 0.824 ± 0.171 | 0.928 ± 0.014 | 0.854 ± 0.170 | 0.864 ± 0.098 |
| `pose_tcn` | 2 s | 0.791 ± 0.175 | 0.683 ± 0.180 | 0.997 ± 0.003 | 0.667 ± 0.283 | 0.800 ± 0.134 |
| `pose_tcn` | 4 s | 0.879 ± 0.159 | 0.831 ± 0.238 | 0.964 ± 0.022 | 0.826 ± 0.269 | 0.877 ± 0.143 |
| `pose_tcn` | 6 s | 0.865 ± 0.158 | 0.818 ± 0.232 | 0.951 ± 0.065 | 0.813 ± 0.275 | 0.862 ± 0.137 |

Selection tied four ways: `pose_lstm` at 6 s won accuracy, `pose_tcn` at 4 s
precision, and `pose_lstm` and `pose_tcn` at 2 s shared recall (0.997), one win
each. The highest mean accuracy breaks such a tie (decided 14 December), which
selects `pose_lstm` at 6 s (0.882, against 0.879 for `pose_tcn` at 4 s). Its
errors concentrate in the `khaelano` round (accuracy 0.765,
specificity 0.658); accuracy is 0.931 on
`rafly` and 0.951 on `arifki`. With YOLO11x-pose the best camera
combination reached 0.912.

## Same subjects and attempts

The two tables above cover different test attempts. On the 677 attempts both
selected models tested (`khaelano`, `rafly`, `arifki`):

| System | Accuracy | Precision | Recall | Specificity | F1 |
| --- | --- | --- | --- | --- | --- |
| Camera, `pose_lstm` 6 s | 0.882 ± 0.102 | 0.824 ± 0.171 | 0.928 ± 0.014 | 0.854 ± 0.170 | 0.864 ± 0.098 |
| CSI, `pcspec_gru` 6 s | 0.825 ± 0.061 | 0.743 ± 0.126 | 0.870 ± 0.103 | 0.802 ± 0.135 | 0.789 ± 0.053 |

Per subject (accuracy, CSI against camera): `khaelano` 0.876 against
0.765, `rafly` 0.841 against 0.931,
`arifki` 0.758 against 0.951.

## Errors per activity (selected models)

| Activity | CSI errors / attempts | Camera errors / attempts |
| --- | --- | --- |
| `walk_to_stand` | 14.6 / 32 (46 %) | 3.8 / 24 (16 %) |
| `walk_to_sit` | 28.4 / 128 (22 %) | 15.8 / 96 (16 %) |
| `sit_to_walk` | 27.2 / 125 (22 %) | 22.4 / 93 (24 %) |
| `stand_to_sit` | 23.6 / 128 (18 %) | 8.4 / 96 (9 %) |
| `sit_to_stand` | 20.6 / 126 (16 %) | 8.8 / 94 (9 %) |
| `stand_to_walk` | 3.6 / 31 (12 %) | 3.6 / 23 (16 %) |
| `stand` | 0 / 24 (0 %) | no video |
| `sit_to_fall` | 19.2 / 94 (20 %) | 5.8 / 70 (8 %) |
| `walk_to_fall` | 8.4 / 127 (7 %) | 6.0 / 91 (7 %) |
| `stand_to_fall` | 6.4 / 127 (5 %) | 6.4 / 90 (7 %) |

## Final models

Both were tuned and trained on every attempt of their datasets (about 80:20
training to validation) and exported to `artifacts/model/` (DVC `4d874cba`):

- `pcspec_gru-6s` (run `thesis_csi/final-20261213`): unchanged since 13 December.
- `camera/pose_lstm-6s` (from run `20261214T050949117656Z`): learning rate
  0.00276, hidden 128, dropout 0.393, best epoch 39 of 51; maximum PyTorch–ONNX
  logit error 3.8e-6. The bundle carries `yolo11n-pose.pt`. On the live-test
  laptop's CPU (on battery, nothing else running), 80 s of recorded video were
  posed at about 19.5 frames/s; every window was scored, with a median of 0.89 of
  its 15 Hz steps holding a frame (minimum 0.71), about 0.32 s after its end.

## Limits

- Three or four subjects: the spread between subjects is larger than the
  differences between models of one window length, so these do not show that one
  network is better.
- The camera was trained on two subjects per round, the CSI on three plus
  standing and empty-room data.
- Offline, every video frame was posed; live, about one step in ten has no
  frame, so live camera inputs are sparser than in training.
- The validation loss of the final models comes from sessions they were
  trained on and does not estimate performance on a new subject.
- All sessions come from one room; the live test on a new subject is pending.
