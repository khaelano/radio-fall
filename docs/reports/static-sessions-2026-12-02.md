# The empty-room and standing sessions in training, 2 December 2026

Four sessions of 2 December joined `DATASETS`: 27 minutes of the empty room
(`empty_room`) and 8 standing trials each of `khaelano`, `akmal` and `rafly`
(`stand_<name>`). `02_preprocess` keeps only standing windows that lie wholly
inside the 8 s action cue, because the participants moved into position in the
3 s countdown ([project knowledge](../project-knowledge.md)). This report asks
whether training on these sessions changes `pcspec_gru` on the session
holdouts, and how the models behave on the static scenes. It then scores the
countdown, which the training data leaves out.

In short:

- **Fall detection did not change measurably.** On the four participant
  holdouts, the paired change in attempt AUC from adding the sessions was
  −0.012 to +0.016 per fold, and 11 of 20 paired seeds were higher. Only the
  `arifki` holdout was higher in all five seeds (+0.016). Reshuffling the split
  when the sessions were added moved the same holdouts by up to 0.024.
- **The models were already silent on stillness.** In both conditions, no
  window of a held-out participant standing still, of the empty room or of
  the continuous recordings reached 0.5. The highest scores were 0.05, 0.12
  and 0.32, all with the new sessions in training.
- **Moving into position raised alarms.** On all 4 s windows of the
  held-out standing trials, the countdown alarmed at 0.5 in 38–53 % of
  `khaelano`'s and `akmal`'s trials and in none of `rafly`'s. At the
  calibrated thresholds the rate was 41–54 %, about twice the calibrated
  false-positive rate on those participants' cued non-falls (0.23–0.24). The standing data did not reduce it,
  since it holds no countdown.
- **Non-falls with walking alarm more often than posture changes in place.**
  Over the 40 runs, 35–41 % of held-out walking-related non-falls reached 0.5,
  against 10–15 % of sitting down and standing up.
- Nothing was exported or published, and the live detector is unchanged.

## Conditions

- **Data.** The nine `DATASETS` of `03_training` from the `02_preprocess`
  rerun of 2 December (commit `b351b3f`). `pcspec_gru` reads the signed
  difference from the diagnostic `export_signed.py`.
- **Split.** The seed-42 random attempt split of `03_training`, computed on
  all nine datasets. With `HELD_OUT_SESSION`, every attempt of the held-out
  participant's session, and of their standing session where they have one, is
  tested; the other sessions' test attempts join training. `KEEP_SPLIT` keeps
  the random split of `continuous_non_fall` (7/2/3 of 12 recordings for
  training/validation/test) and of `empty_room` (16/5/6 of 27 segments), so
  every fold tests both. Model seeds 42–46 change the initialisation and
  batch order; the split stays at seed 42.
- **Folds.** `khaelano`, `akmal` and `rafly` are held out with their standing
  session, and `arifki`, who has none, alone. "With" trains on every other
  dataset. "Without" drops the training and validation attempts of the four
  new sessions after the split, so the other attempts keep their assignment
  and both conditions score the same test windows. The dropped data are 620 of
  3,979–4,314 training and validation windows at 4 s (16 %) in the first three
  folds and 636 of 4,524 (14 %) for `arifki`: 588 empty-room windows and 16
  per standing session.
- **Model.** `pcspec_gru` with the published recipe: 4 s windows and burst
  labels. Burst labels change only the training and validation fall windows.
- **Test sets.** 232 attempts with 88 falls per held-out participant (231
  with 87 for `akmal`); 8 standing trials with 16 windows inside the action
  cue; 6 empty-room segments (168 windows, 0.10 h); 3 continuous recordings
  (445 windows, 0.25 h).
- **Scores.** As in the [`arifki` report](arifki-evaluation-2026-12-02.md):
  the attempt score is the highest window score, and the action-cue window AUC
  compares windows centred in the action cue. The calibrated rule takes ten
  random non-fall attempts of the held-out session and a 0.2 target, scores
  the other attempts and averages 200 draws. On the empty room and the
  continuous recordings it counts alarm episodes, merging alarmed windows less
  than 4 s apart.
- **Countdown.** `runs.py` tests a standing trial only on its windows inside
  the action cue. The countdown scoring reloads the 30 runs with a held-out
  standing session and scores every 4 s window of its 14 s trials: 3 s of
  countdown, 8 s of standing and 3 s of recovery. Windows start every 2 s, the
  hop of the test windows, and also every 0.25 s, closer to a live sliding
  window. A window holding any countdown sample counts as countdown. Before
  scoring, each model reproduced its saved predictions of the standing test
  windows (largest difference 2.3 × 10⁻⁸).

## Results

### Fall detection

| `pcspec_gru`, 4 s, burst | Without | With | Paired change (range) | Seeds higher | Calibrated recall | Calibrated FPR |
| --- | --- | --- | --- | --- | --- | --- |
| `khaelano` held out | 0.958 | 0.955 | −0.002 (−0.010 to +0.018) | 1 of 5 | 0.934 → 0.937 | 0.226 → 0.232 |
| `akmal` held out | 0.993 | 0.990 | −0.003 (−0.032 to +0.010) | 3 of 5 | 0.996 → 0.992 | 0.234 → 0.242 |
| `rafly` held out | 0.904 | 0.893 | −0.012 (−0.042 to +0.028) | 2 of 5 | 0.815 → 0.792 | 0.215 → 0.219 |
| `arifki` held out | 0.922 | 0.938 | +0.016 (+0.010 to +0.026) | 5 of 5 | 0.892 → 0.919 | 0.236 → 0.239 |

Values are attempt AUC means of five seeds. The seed ranges of the two
conditions overlap in every fold; on `rafly`, for example, they are
0.889–0.919 without and 0.866–0.922 with. The action-cue window AUC moved by
−0.008 to +0.019, in the same direction as the attempt AUC in each fold.

Only `arifki` was higher in every seed. If the change in each seed were a coin
flip, at least one of four folds would show five of five in one direction with
a probability of about 0.23, so this result alone does not show an effect.
`arifki` is the one fold in which "with" adds all three standing sessions, but
its gain is about the size of the split's effect below.

"Without" trains on the same datasets as the `arifki` report's runs with
`arifki` in training (and as its `arifki` holdout), on the split reshuffled by
the new sessions. Those runs gave 0.961, 0.984, 0.928 and 0.913 for
`khaelano`, `akmal`, `rafly` and `arifki`; here they gave 0.958, 0.993, 0.904
and 0.922. The test attempts are the same, so reassigning the training and
validation attempts alone moved the holdouts by up to 0.024.

### Standing still, the empty room and continuous data

| Test data | Alarms at 0.5, both conditions | Alarms at the calibrated thresholds | Highest window score, without / with |
| --- | --- | --- | --- |
| Held-out standing, inside the action cue (8 trials) | none | none | 0.037 / 0.053 |
| `empty_room` (6 segments, 0.10 h) | none | none | 0.061 / 0.123 |
| `continuous_non_fall` (3 recordings, 0.25 h) | none | 0–0.13 episodes per hour | 0.25 / 0.32 |

One episode in 0.25 h counts as four per hour, so 0.13 per hour means an
episode in a few of the 200 calibration draws. The median calibrated threshold per fold and
condition was 0.30–0.86. With or without the new sessions, the models scored
a still person and an empty room far below any threshold, so these sessions
had no false alarms to remove.

### Moving into position

Share of the 8 held-out standing trials whose highest window in each part of
the trial reached the threshold (windows every 2 s, means of five seeds):

| Held out | Countdown at 0.5, without / with | Countdown, calibrated, without / with | Standing | Recovery |
| --- | --- | --- | --- | --- |
| `khaelano` | 0.38 / 0.43 | 0.42 / 0.41 | 0 | ≤ 0.002 |
| `akmal` | 0.53 / 0.45 | 0.54 / 0.41 | 0 | 0 |
| `rafly` | 0 / 0 | 0 / 0 | 0 | 0 |

With windows every 0.25 s the rates were within 0.05 of these. The countdown
alarms came from a few trials; trials 1–2 face front, 3–4 left, 5–6 back and
7–8 right. For `khaelano`, trials 5 and 6 alarmed in all 10 runs, and trials
3 and 4 in 6 of 10. For `akmal`, the first trial of each direction alarmed:
trials 1 and 7 in all 10 runs, trial 5 in 7 and trial 3 in 6, as did trial 6
in 6. No `rafly` countdown window scored above 0.04. Adding the
standing data did not lower the rate: the standing windows contain no
countdown.

`rafly` was the participant who hardly moved in the countdown (1.2 % of
samples above the empty room's 99th percentile, against 5.2 % for `khaelano`
and 3.8 % for `akmal`). Per trial, the median countdown score over the 10 runs
rose with that share (Spearman 0.48) and with the countdown's motion peak
(0.45), but not uniformly. `akmal`'s trial 3 had no countdown sample above
the floor and alarmed in 6 of 10 runs, while trial 4, with 6.4 %, alarmed in
none. The motion envelope therefore explains only part of the scores.

Before the action-cue rule, a seed-42 check run on the same split trained on
the standing countdown windows of the other trials as non-falls, with the
participants' main sessions in training too. Two of its six standing test
trials still scored 0.99 at 4 s, both in the countdown of trial 5. Sixteen
countdowns per person may therefore not be enough to teach the model this
movement.

### Which non-falls alarm

| Held-out activity, 40 runs | Attempts reaching 0.5 | Median attempt score |
| --- | --- | --- |
| `stand_to_sit` | 10 % | 0.07 |
| `sit_to_stand` | 15 % | 0.07 |
| `sit_to_walk` | 35 % | 0.31 |
| `stand_to_walk` | 35 % | 0.30 |
| `walk_to_stand` | 40 % | 0.36 |
| `walk_to_sit` | 41 % | 0.35 |
| `sit_to_fall` | 80 % | 0.97 |
| `stand_to_fall` | 94 % | 0.99 |
| `walk_to_fall` | 96 % | 0.99 |

The non-falls that involve walking reached 0.5 three to four times as often
as sitting down or standing up in place. `pcspec_gru` reads the sample-to-sample
change in amplitude, which removes the static level, so the posture at the end
of a movement reaches the model only through the movement itself. The training
data hold no running, hurrying or turning on the spot as non-falls. One
possible explanation of the countdown alarms is that a brisk movement followed
by stillness resembles a fall to this input. That fits the activity rates and
the partial relation with countdown motion, but it was not tested.

## Limits

- One split (seed 42); the model seeds vary initialisation and batch order
  only. Each holdout is one participant on one day, in the same room.
- Each standing session has 8 trials, and four trials per person carried most
  of the countdown alarms. The rates describe these trials, not a population
  of positioning movements.
- A trial starts at its countdown, so the countdown holds only the last 3 s of
  moving into position. Movement before it was not recorded as part of the
  trial.
- Neither condition trains on countdown windows, so this evaluation cannot say
  whether they would help.
- The empty-room and continuous test shares are 6 and 15 minutes.
- No model was exported or published; the published bundles predate these
  sessions.

## Reproduction

The harness is in the Git-ignored
`artifacts/notebooks/diagnostics/20261202-static-evaluation/`. `runs.py plan`
trains patched in-memory copies of `03_training` at commit `3571db0` (40 runs,
about 55 minutes on the RTX 4070 SUPER), into the harness's `runs/` directory,
so that 04–06 do not select them. The notebooks are cut before "Reload a saved
model", so nothing is exported. `runs.json` maps each run key to its folder.
`score.py` writes `scores.csv` and prints the fold summaries. `countdown.py`
reloads the 30 runs with a held-out standing session, checks them against
their saved predictions and writes `countdown.csv` (every window) and
`countdown_summary.csv`. The check run before the action-cue rule is
`artifacts/notebooks/03_training/20261202T095207751825Z`.
