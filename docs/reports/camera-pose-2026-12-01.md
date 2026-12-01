# Camera pose model against the CSI model, 1 December 2026

The thesis needs a camera comparison for the CSI detector. The earlier camera
path used YOLO pose keypoints with hand-set thresholds and was removed on
26 October. This report replaces it with a pose sequence model trained on the
same windows, labels and attempt split as `pcspec_gru`. It asks two questions:
how well does the camera detect falls in a session it was not trained on, and
how does it compare with the CSI model trained on the same session?

In short:

- **The camera result depends on where the camera stood.** In the `rafly` view,
  the whole body stays in frame after a fall. There `pose_tcn` ranked attempts
  at an AUC of 0.972 and caught 96 % of falls at a calibrated false-positive
  rate of 0.21. `pcspec_gru` reached 0.874 and 79 % at 0.23. In the `khaelano`
  view the lying person leaves the bottom of the frame. There `pose_tcn` reached
  0.855 and 76 %, and `pcspec_gru` 0.914 and 85 % (4 s, burst labels, five
  seeds each).
- **The CSI model was steadier across the two directions** (0.874 and 0.914)
  than the camera (0.972 and 0.855). The data cannot separate camera view,
  participant and day, because each holdout changes all three.
- **Single threshold cues fail in the harder view.** The best single cue (the
  change of box height/width) reached 0.918 on `rafly` but 0.705 on `khaelano`.
  The fastest downward speed reached 0.882 and 0.629. On `khaelano` the learned
  models were 0.11–0.15 above the better cue.
- **The camera configuration cannot be chosen fairly.** Validation attempts come
  from the training session, where most configurations separate falls almost
  perfectly, so validation cannot select window length, labels or model. On `khaelano`, the 12 camera
  configurations ranged from 0.745 to 0.920.

## Data

Only two sessions were recorded with video: `khaelano` (4 November, a clip per
attempt, migrated to format 3) and `rafly` (30 November, 22 continuous
Matroska segments). Both are 1280 × 720 at about 30 fps. Every one of the 232
accepted attempts of each session has video for its whole CSI segment, with no
gap over 0.5 s on `rafly`. Frames are matched to windows by the host time at
which their read completed. That is the clock of the CSI windows, but exposure
time and USB delay are unknown. The `khaelano` camera stood at one end of the
room. The `rafly` camera saw the room from a wider angle, with a chair in the
foreground.

## Method

- **Poses.** YOLO11x-pose (Ultralytics 8.4.224, COCO weights, not fine-tuned)
  ran at 640 px on every frame inside the CSI segments, keeping up to five
  people at box confidence 0.1 or more. That is 103,523 frames for `khaelano`
  and 65,516 for `rafly`, in 19 and 11 minutes on the RTX 4070 SUPER. A person
  with box confidence 0.3 or more was found in 78.5 % and 92.8 % of the frames.
  Two or more such people appeared in 0.7 % and 1.0 %. Each frame keeps one
  person: the most confident, or, within 1 s of the previous choice, the
  highest box confidence plus overlap with the previous box.
- **Features.** Each CSI window is resampled at 15 Hz to the nearest frame
  within half a step. Every step has 62 features:
  - presence and box confidence;
  - box centre, width, height and log height/width;
  - keypoints relative to the box centre (zero below confidence 0.3) and their
    confidences;
  - box velocities.

  Positions are relative to the window's median box centre, and lengths are
  divided by its median box diagonal. Absolute image position is not used.
- **Models.** `pose_gru` is a projection, a bidirectional GRU (64), and mean and
  max pooling. `pose_tcn` is four residual dilated convolutions (dilations 1–8,
  about 2 s of context), with the same pooling. Each has about 54,000
  parameters. Training augments every batch with a horizontal flip that swaps
  left and right keypoints, a 0.9–1.1 scale, and keypoints and steps dropped at
  p = 0.1 and 0.05. It uses AdamW and a class-balanced loss, and keeps the
  checkpoint with the lowest validation balanced log loss (patience 12). One
  model takes about 2 s to train. Two runs of the notebook gave identical
  metrics.
- **Split and labels.** The split is the one `03_training` builds for
  `DATASETS = ("khaelano", "rafly")`: a stratified attempt split with seed 42,
  then every attempt of the held-out session tested. The other session's
  validation attempts choose the checkpoint. Burst labels keep training fall
  windows whose middle half holds the CSI main burst. Cue labels keep every
  window centred in the action cue. Test windows are the same in both cases.
- **CSI model.** `pcspec_gru` with its published settings (signed difference,
  burst labels, 4 s) was trained on the same holdouts by
  `artifacts/notebooks/diagnostics/20261201-camera-comparison/csi_runs.py`.
  Its test windows were checked to be identical to the camera's.
- **Threshold cues.** Two window scores stand for the removed rules: the fastest
  downward speed of the box centre (box diagonals per second, three-step mean),
  and the drop in log height/width from the first to the last third of the
  window. Their AUC bounds any threshold on that cue alone.
- **Scores.** These follow the [cue timing report](cue-timing-2026-12-01.md):
  - attempt AUC, where an attempt's score is its highest window score;
  - action-cue window AUC;
  - calibrated rates, with a threshold set on ten random non-fall attempts of
    the held-out session for a 0.2 false-positive rate, over 200 draws.

  Model seeds are 42–46. Each holdout has 232 attempts, 88 of them falls.

## Detections around a fall

Before the CSI main burst (−4 to −1 s), a person was detected in 93 % of
`khaelano` frames, with a mean keypoint confidence of 0.61. On `rafly` the
figures were 100 % and 0.75. From 2 to 6 s after the burst, `khaelano` fell to
31 % and 0.09, while `rafly` kept 76 % and 0.45. A frame without a detection
counts as confidence 0. In the `khaelano` view, the lying person is mostly cut
off at the bottom edge or not detected, so a rule on keypoint geometry has
nothing to measure once the person is down.

## Results

### Matched comparison (4 s, burst labels)

| Held out | Model | Attempt AUC (range) | Action-cue window AUC | Calibrated false-positive rate / recall |
| --- | --- | --- | --- | --- |
| `rafly` | `pose_tcn` | 0.972 (0.960–0.985) | 0.963 | 0.209 / 0.961 |
| `rafly` | `pose_gru` | 0.882 (0.790–0.920) | 0.871 | 0.207 / 0.795 |
| `rafly` | `pcspec_gru` (CSI) | 0.874 (0.864–0.897) | 0.824 | 0.233 / 0.786 |
| `rafly` | height/width cue | 0.918 | 0.856 | 0.243 / 0.857 |
| `rafly` | downward speed cue | 0.882 | 0.871 | 0.225 / 0.774 |
| `khaelano` | `pcspec_gru` (CSI) | 0.914 (0.910–0.921) | 0.862 | 0.228 / 0.852 |
| `khaelano` | `pose_tcn` | 0.855 (0.826–0.914) | 0.883 | 0.243 / 0.759 |
| `khaelano` | `pose_gru` | 0.812 (0.775–0.855) | 0.893 | 0.244 / 0.638 |
| `khaelano` | height/width cue | 0.705 | 0.661 | 0.232 / 0.517 |
| `khaelano` | downward speed cue | 0.629 | 0.690 | 0.222 / 0.241 |

Paired by seed, `pose_tcn` minus `pcspec_gru` was +0.080 to +0.120 on `rafly`
(all five seeds) and −0.088 to +0.004 on `khaelano` (four of five lower).
`pose_gru` was below `pcspec_gru` in all five `khaelano` seeds (−0.066 to
−0.140). On `rafly` it was below in two seeds and above in three. Trained with
`akmal` and the continuous data as well, `pcspec_gru` reached 0.897 on `rafly`
in the cue timing report. The single-session training here gives 0.874.

At the calibrated threshold, `pcspec_gru` flagged 58 % of `rafly` sit-to-fall
attempts, against 92 % for `pose_tcn`. It also flagged 43 % of `rafly`
walk-to-stand attempts, against 11 % for `pose_tcn`. On `khaelano`, the falls
flagged by `pose_tcn` were 65 % (sit), 80 % (stand) and 80 % (walk), against
70 %, 86 % and 96 % for `pcspec_gru`.

### All camera configurations

Attempt AUC, mean of five seeds:

| Held out | Model | Labels | 2 s | 4 s | 6 s |
| --- | --- | --- | --- | --- | --- |
| `rafly` | `pose_tcn` | burst | 0.987 | 0.972 | 0.904 |
| `rafly` | `pose_tcn` | cue | 0.950 | 0.929 | 0.941 |
| `rafly` | `pose_gru` | burst | 0.963 | 0.882 | 0.908 |
| `rafly` | `pose_gru` | cue | 0.951 | 0.882 | 0.894 |
| `khaelano` | `pose_tcn` | burst | 0.792 | 0.855 | 0.906 |
| `khaelano` | `pose_tcn` | cue | 0.767 | 0.834 | 0.920 |
| `khaelano` | `pose_gru` | burst | 0.823 | 0.812 | 0.811 |
| `khaelano` | `pose_gru` | cue | 0.845 | 0.745 | 0.791 |

No configuration was best in both directions. `pose_tcn` at 6 s came closest to
`pcspec_gru` on `khaelano` (0.920 with cue labels), but it was picked after
seeing the test results. At 4 and 6 s, the mean validation balanced log loss
of a configuration was 0.0005–0.15. Validation in the training session
separates falls almost perfectly in most configurations, and its loss does not
predict the result on the other session. On `rafly`, the 2 s action-cue window
AUC was 0.76–0.82, below the 4 and 6 s values. This matches the 2 s edge window
of the 1 s countdown described in the cue timing report.

## Interpretation

The camera does not perform uniformly better or worse than CSI here. Its
result follows the view: where the fallen person stays visible, even one
geometric cue beats the CSI model. Where the person drops out of the frame, the
camera loses its main evidence after the fall, and the learned models trail CSI
by 0.06–0.10 at 4 s. A likely reason for the larger gap on `khaelano` is that
the camera model was trained on `rafly`, where people seldom left the frame.
The keypoint and step dropout only imitates that. This explanation has not been
tested. CSI has no line-of-sight limit of this kind, which fits its smaller
difference between directions. However, `pcspec_gru` was designed on random
splits that included `khaelano`, which may favour it on that holdout.

## Limits

- Two sessions, each with one participant, one day and one camera position.
  Every holdout changes all three, and the seed ranges do not cover that
  variation.
- The camera design (features, models, augmentation) was set once, after
  looking at frames from both sessions, and was not tuned. Burst labels come
  from the CSI main burst; cue labels gave a similar spread.
- Every `rafly` fall used the 1 s / 3 s timing, so timing is confounded with
  class in that session.
- Frame times carry an unknown exposure and USB delay, small against 2–6 s
  windows.
- No idle (continuous) recording has video, so camera false alarms per hour are
  not measured.

Code and runs: `notebooks/latest/07_camera_pose.ipynb` (run
`artifacts/notebooks/07_camera_pose/20261201T012446254218Z`), pose tables in
`data/processed/camera_pose/`, and CSI runs listed in
`artifacts/notebooks/diagnostics/20261201-camera-comparison/csi_runs.json`.
