# Evaluation report: CSI against camera fall detection, 13 December 2026

This report interprets the offline part of the
[thesis evaluation](../thesis-evaluation.md). The
[results record](thesis-loso-2026-12-13.md) holds the full tables for all
18 combinations; this report adds analyses of the same saved predictions: how
far the threshold, the window rule, the seeds and the model selection influence
the result, and where each system fails. No model was retrained. The live test on a
new subject is pending, so nothing here describes live performance.

## Summary

- **Main result.** On unseen subjects, the selected CSI model (`pcspec_gru`, 6 s)
  classified 0.838 ± 0.048 of attempts correctly, with recall 0.903 and
  specificity 0.798 (four subjects). The selected camera model (`pose_tcn`, 6 s)
  reached 0.912 ± 0.137, with recall 0.975 and specificity 0.873 (three
  subjects). Always answering "no fall" would score 0.630.
- **The comparison is not settled.** The camera is ahead on two of the three shared
  subjects and behind on the third. Its mean hides two near-perfect rounds and one
  poor one (0.754).
- **False alarms are the main weakness of both systems.** The CSI model raises 118
  false alarms in 594 non-fall attempts and misses 34 of 348 falls; the camera
  raises 55 in 426 and misses 7 of 251.
- **A longer window helps CSI more than another network.** From 2 to 6 s, accuracy
  rises for every CSI model and every subject. The three networks at 6 s lie
  within 0.006 of each other.
- **CSI ranks attempts better than it decides them.** Its attempt AUC is 0.943. An
  ideal threshold per run would give accuracy 0.899 instead of 0.838.
- **The systems fail on different attempts.** Of 677 shared attempts, both
  were wrong on only three. Combining them is untested but worth trying.

## What was evaluated

| | CSI | Camera |
| --- | --- | --- |
| Input | Spectrum of five principal components per receiver, four receivers | Body keypoints per frame, 15 Hz |
| Held-out subjects | `akmal`, `khaelano`, `rafly`, `arifki` | `khaelano`, `rafly`, `arifki` |
| Test attempts at 6 s (falls / non-falls) | 942 (348 / 594) | 677 (251 / 426) |
| Models | `pcspec_gru`, `pcspec_lstm`, `pctcn` | `pose_gru`, `pose_lstm`, `pose_tcn` |
| Windows | 2, 4 and 6 s | 2, 4 and 6 s |

Each round holds out every attempt of one subject. A random search of 20
configurations chooses the settings on validation attempts of the other subjects,
and the best is trained with seeds 42–46. An attempt counts as a fall when any
of its windows reaches probability 0.5; the threshold is not calibrated. Rates are
averaged over seeds within a subject, then reported as mean ± sample SD over
subjects. The camera has no video of `akmal`, the standing trials or ten `arifki`
falls, so the two test sets differ; the comparison below uses only shared
attempts.

## Overall performance

| Selected model | Accuracy | Precision | Recall | Specificity | F1 | Attempt AUC |
| --- | --- | --- | --- | --- | --- | --- |
| CSI, `pcspec_gru` 6 s | 0.838 ± 0.048 | 0.744 ± 0.090 | 0.903 ± 0.106 | 0.798 ± 0.115 | 0.806 ± 0.039 | 0.943 ± 0.034 |
| Camera, `pose_tcn` 6 s | 0.912 ± 0.137 | 0.869 ± 0.222 | 0.975 ± 0.023 | 0.873 ± 0.217 | 0.908 ± 0.137 | 0.965 ± 0.044 |

| Summed confusion matrix | Falls detected | Falls missed | False alarms | Correct non-falls |
| --- | --- | --- | --- | --- |
| CSI | 314.0 | 34.0 | 118.0 | 476.0 |
| Camera | 244.4 | 6.6 | 54.8 | 371.2 |

Cells are averages over five seeds, so they can be fractional. Precision
depends on the share of falls among the test attempts, 37 % here. Falls are far rarer
in daily life, where the same specificity would give a much lower precision.

With so few subjects, the means are uncertain. A 95 % t-interval for accuracy
runs from about 0.76 to 0.91 for CSI and has a half-width of 0.34 for the
camera, which says almost nothing beyond the individual subjects.

## Results per held-out subject

![Accuracy per held-out subject with the five seeds](figures/thesis-evaluation-2026-12-13/accuracy-per-subject.png)

| System | Subject | Accuracy | Precision | Recall | Specificity | AUC | Seed range of accuracy |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CSI | `akmal` | 0.855 | 0.718 | 0.998 | 0.774 | 0.988 | 0.833–0.887 |
| CSI | `khaelano` | 0.880 | 0.810 | 0.884 | 0.878 | 0.949 | 0.858–0.892 |
| CSI | `rafly` | 0.846 | 0.821 | 0.761 | 0.895 | 0.920 | 0.795–0.879 |
| CSI | `arifki` | 0.769 | 0.628 | 0.969 | 0.646 | 0.913 | 0.719–0.808 |
| Camera | `khaelano` | 0.754 | 0.613 | 0.970 | 0.622 | 0.916 | 0.690–0.797 |
| Camera | `rafly` | 0.982 | 0.998 | 0.955 | 0.999 | 0.979 | 0.974–0.987 |
| Camera | `arifki` | 0.999 | 0.997 | 1.000 | 0.999 | 1.000 | 0.995–1.000 |

The CSI model errs in opposite directions: on `akmal` and `arifki` it finds nearly
every fall but raises many false alarms, while on `rafly` it misses a quarter of
the falls. One fixed threshold therefore sits too low for some subjects and
too high for another. The seed alone moves accuracy by 0.03 to 0.09 for CSI, so
a single training run is not a reliable result.

## Window length and network

![Accuracy against window length for the selected model families](figures/thesis-evaluation-2026-12-13/window-length.png)

| Mean accuracy | 2 s | 4 s | 6 s |
| --- | --- | --- | --- |
| `pcspec_gru` | 0.645 | 0.768 | 0.838 |
| `pcspec_lstm` | 0.677 | 0.788 | 0.832 |
| `pctcn` | 0.643 | 0.780 | 0.832 |
| `pose_gru` | 0.838 | 0.903 | 0.906 |
| `pose_lstm` | 0.831 | 0.907 | 0.911 |
| `pose_tcn` | 0.818 | 0.894 | 0.912 |

From 2 to 6 s, accuracy rises in all 21 combinations of model and held-out subject, by 0.11 to
0.26 for CSI and 0.02 to 0.17 for the camera. The camera gains little after 4 s.
A longer window holds more of the movement around the fall and gives an attempt fewer
windows that can raise an alarm; the evaluation does not separate these effects.
The cost is delay: a detector has to wait for the window to contain the fall,
which the live test will measure.

Differences between networks at 6 s (0.006 for CSI and for the camera) are smaller
than the seed range, so the results do not show that one network is better.

## Why the systems raise false alarms

### Threshold

| Accuracy | At 0.5 | Best threshold per run | Difference |
| --- | --- | --- | --- |
| CSI, mean | 0.838 | 0.899 | 0.061 |
| CSI, `akmal` | 0.855 | 0.957 | 0.102 |
| CSI, `khaelano` | 0.880 | 0.893 | 0.013 |
| CSI, `rafly` | 0.846 | 0.869 | 0.023 |
| CSI, `arifki` | 0.769 | 0.877 | 0.108 |
| Camera, mean | 0.912 | 0.950 | 0.038 |
| Camera, `khaelano` | 0.754 | 0.865 | 0.111 |

The best threshold is chosen on the test attempts themselves, so the middle column
is an upper bound, not an achievable result. It shows that up to about six points of the
CSI error come from where the scores lie rather than from their order. A fixed 0.5
was decided beforehand and remains the reported result.

Camera errors are more often confident: 80 % of its false alarms score at least 0.9,
against 48 % for CSI.

### Windows per attempt

A fall attempt keeps only windows centred in the action cue, while other
attempts also keep preparation and resting windows. Because the highest window decides,
non-falls have more chances to raise an alarm: about 3.4 windows against 1.8 for falls
in `khaelano`. Scoring every attempt on its action-cue windows
alone measures this effect:

| | Accuracy, all windows | Accuracy, action cue only | Specificity, all windows | Specificity, action cue only |
| --- | --- | --- | --- | --- |
| CSI | 0.838 | 0.842 | 0.798 | 0.805 |
| Camera | 0.912 | 0.927 | 0.873 | 0.898 |
| Camera, `khaelano` | 0.754 | 0.801 | 0.622 | 0.697 |

For CSI the rule hardly matters: 95 % of its false alarms peak during the action itself,
so it confuses movements with falls. For the camera on `khaelano`, 60 % of the false
alarms peak before or after the action, yet removing those windows closes only about
a fifth of the specificity gap to the other subjects, because many attempts also alarm during the action.

## Errors per activity

![Misclassified attempts per activity and held-out subject](figures/thesis-evaluation-2026-12-13/errors-activity-subject.png)

- **Walking to a standstill** (`walk_to_stand`) causes the highest CSI false-alarm rate, 46 %,
  but it has only eight attempts per subject and varies from 2 % (`khaelano`) to 85 %
  (`akmal`).
- **Sitting down and getting up.** The other transitions with 32 attempts per
  subject are misclassified in 16–22 % of attempts by CSI, with `arifki` at
  30–42 %.
- **Falls from a chair** (`sit_to_fall`) are the falls CSI misses most, 20 % overall
  and 51 % for `rafly`. `stand_to_fall` and `walk_to_fall` are missed in 5 % and 7 %.
- **Standing still** never raised a CSI alarm in 24 attempts. The empty room was used for training
  only, so its false-alarm rate was not tested.
- **The camera** errs on every kind of non-fall of `khaelano` (22–50 %) and almost
  nowhere else. Its few misses are mainly `rafly`'s falls from sitting and standing and
  `khaelano`'s from walking.

Many CSI errors repeat: 50 of the 594 non-falls were false alarms with all five seeds, and
15 of the 348 falls were missed by all five. More seeds would not correct these.

## CSI against camera on the same attempts

| Subject | Attempts | CSI accuracy | Camera accuracy | CSI minus camera |
| --- | --- | --- | --- | --- |
| `khaelano` | 232 | 0.876 | 0.754 | +0.122 |
| `rafly` | 231 | 0.841 | 0.982 | −0.141 |
| `arifki` | 214 | 0.758 | 0.999 | −0.241 |
| Mean ± SD | 677 in total | 0.825 ± 0.061 | 0.912 ± 0.137 | −0.087 |

The sign changes between subjects, so three subjects cannot establish a general
advantage. CSI varies less between subjects; the camera is better
where it works.

One likely reason for the camera's result on `khaelano` is its view: the camera stood elsewhere than
for `rafly`, and this round trains only on `rafly` and `arifki`. Participant,
day and view change together, so the cause is not established. The same caution applies to the near-perfect
rounds, which show performance in one room and perhaps one view, not for a camera
placed anywhere.

Taking the majority of the five seeds per attempt:

| Attempts | Both right | Only CSI wrong | Only camera wrong | Both wrong |
| --- | --- | --- | --- | --- |
| 251 falls | 216 | 28 | 6 | 1 |
| 426 non-falls | 304 | 73 | 47 | 2 |

The errors hardly overlap, which makes a combined system promising. Its gain is not known: it needs
a rule for disagreements, fixed before testing.

## How robust the selection is

The selected combination was chosen by its accuracy, precision and recall on the held-out
subjects, the same data that is reported. The reported result of the winner is
therefore somewhat optimistic. As a check, the choice was repeated for each subject from the
other subjects' results only (ties decided by accuracy):

| | Selected on all subjects | Selected without the tested subject | Chosen combinations |
| --- | --- | --- | --- |
| CSI accuracy | 0.838 ± 0.048 | 0.821 ± 0.066 | `pcspec_gru` 6 s twice, `pctcn` 6 s, `pcspec_lstm` 6 s |
| Camera accuracy | 0.912 ± 0.137 | 0.899 ± 0.126 | `pose_tcn` 6 s, `pose_gru` 4 s, `pose_lstm` 6 s |

The loss is small (0.017 and 0.012) and the conclusions hold. The choice of 6 s is stable
for CSI; the choice of network is not. This check is not fully independent, because the
models behind the other subjects' results were trained on the tested subject.

Validation loss does not predict the result on a new subject. Among the `pcspec_gru` rounds
at 6 s, `arifki` had the lowest loss (0.086) and the lowest accuracy; for the camera,
`khaelano` had a loss below 0.001 and the worst accuracy. Validation attempts come from the training
subjects' sessions and do not represent a new one.

## What can be claimed

| Claim | Supported? |
| --- | --- |
| CSI detects falls of unseen subjects in this room better than the majority baseline | Yes, for all four subjects |
| A 6 s window is better than 2 s for these models | Yes, in every model and subject |
| The selected network is better than the other two | No; differences lie within the seed range |
| The camera is better than CSI | Not in general: on two of three subjects |
| CSI distinguishes a person standing still from a fall | Yes, on 24 attempts of three subjects |
| Either system works in another room or live | Not tested |

## Limits

- **Few subjects.** Three or four held-out subjects, with staged falls on a mattress in one room.
- **Recording order.** Every fall was recorded after every non-fall, with the mattress in place. Holding
  out a subject prevents learning one session's setup, but a regularity shared by all sessions could
  still help ([generalization](generalization-2026-11-22.md)).
- **Different training data.** Per round, the camera learns from two subjects, CSI from three plus
  standing and empty-room recordings. The comparison is between complete systems, not
  between sensors under equal conditions.
- **Short attempts.** One `rafly` and eight `arifki` attempts have no 6 s window and are
  left out at that length, so the window lengths are not compared on exactly the same attempts.
- **Attempts, not time.** Errors are counted per attempt. The evaluation does not give false alarms per hour.
- **Post-hoc analysis.** The threshold, window-rule, overlap and selection checks were planned after the
  results were known. They explain the result and do not replace it.

## Next steps

1. Run the live test with the fixed threshold of 0.5, and report recall, false alarms and latency.
2. If the threshold is to be calibrated, choose it on validation data and test it on a new
   subject, not on these four.
3. Record non-falls with the mattress in place, in mixed order, with more
   `walk_to_stand` attempts.
4. Test the camera with a fixed, documented position to separate the view from the participant.
5. Define a rule for combining both systems before evaluating it.

## Sources

- CSI run `artifacts/notebooks/thesis_csi/loso-20261212`, camera run
  `artifacts/notebooks/04_camera_pose/20261212T170457688295Z`, tables
  `artifacts/notebooks/thesis_csi/aggregate-20261213`.
- Additional tables: `tools/thesis/report_analysis.py`, written to `report/` in the
  aggregate directory. `tools/thesis/report_figures.py` draws the figures from them.
  Both need the run directories, which Git ignores.
