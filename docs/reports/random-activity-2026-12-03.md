# Fast non-fall movement and 6 s windows, 3 December 2026

`random_activity` (`20261203T111937869205Z`) is 30 minutes of continuous
non-fall movement: `khaelano` moved fast (jumping, running and similar) while
`akmal` and `rafly` mostly sat and lay on the bed. This report asks how the
live model handles such movement, whether training on it helps, and whether
6 s windows help where 4 s windows did not.

In short:

- **The live model alarmed on fast movement.** The 3 December
  `pcspec_gru-4s` bundle, which never saw the session, reached 0.5 in 12 % of
  its 840 exported 4 s windows, in 23 of the 30 segments. No idle or
  continuous window had reached 0.5 before.
- **At 4 s, training on the session did not teach it.** On 6 held-out
  segments, adding the other 18 left 16.3 % of live-hop decisions alarmed
  against 17.8 % without them (random split). Weighting them 5× in the loss
  gave 9.7 % but raised the cued non-falls flagged at 0.5 from 0.22 to 0.36.
  The models still alarmed in 6–11 % of the segments they trained on.
- **At 6 s it did.** With the segments weighted 5×, 6 s models alarmed in
  3.0 % (random split) and 3.5 % (`arifki` held out) of decisions, lower than
  the 4 s recipe in all four seeds of both folds, and they fitted their
  training segments (0.3–0.5 %). Fall-attempt AUC was 0.945 and 0.911
  against 0.943 and 0.904 for the 4 s recipe. They still raised 55–100 alarm
  episodes per hour during fast movement.
- The 6 s runs exposed a split bug in `03_training`, fixed in `62c1b88`.

## Conditions

- **Data.** The ten `DATASETS` of `03_training` after the `02_preprocess`
  rerun of 3 December (`63dea9d`); `pcspec_gru` reads the signed difference
  from the diagnostic `export_signed.py`. The session used the receivers,
  radio profile, room and receiver positions of the 2 December sessions
  (confirmed by the collector). All 30 segments were accepted and every
  receiver delivered 0.82–0.84 of its nominal frames.
- **Model.** `pcspec_gru` with the published recipe (burst labels, the
  `tonepool` training settings, checkpoint by validation balanced log loss) at
  4 s and 6 s, model seeds 42–45.
- **Folds.** "random" is the seed-42 random attempt split of all ten datasets
  (no held-out session), the split of the published bundles. "arifki" holds
  out every `arifki` attempt; `random_activity` (which has no `arifki`) keeps
  its random split with `continuous_non_fall` (`KEEP_SPLIT`). In both folds
  its test share is segments 3, 4, 10, 13, 20 and 25, and 18 segments train
  (504 windows at 4 s and 324 at 6 s; the random fold has 5,058 and 3,176
  training and validation windows in all).
- **Conditions.** "without" drops `random_activity`'s training and validation
  segments after the split, so every condition scores the same test windows;
  "with" trains on them; "5×" weights their loss 5× (each batch's weighted
  mean; validation unweighted), now the `03_training` option
  `DATASET_WEIGHTS`.
- **Fast movement at the live hop.** Each checkpoint scores the 6 test
  segments with windows at a 250 ms hop. A decision is one window, at its end;
  only decisions at least 6 s into a segment count, so 4 s and 6 s models
  decide at the same 1,302 times (0.09 h). The live 70 % coverage gate is not
  applied. An alarmed decision more than 4 s after the previous one starts an
  alarm episode, so one episode moves the hourly rate by about 11.
- **Falls.** Cued attempts scored by their highest exported test window
  (2 s hop at 4 s, 3 s at 6 s) at 0.5: the random fold's test attempts of
  `khaelano`, `akmal`, `rafly` and `arifki`, and every `arifki` attempt in its
  fold. Only attempts with a test window at both durations count: 182
  (69 falls) and 224 (85 falls).

## The live model on the session

All 30 segments, the bundle of `03_training/20261203T084135416377Z`:

| Windows | Count | At 0.5 | Episodes per hour | Segments alarmed | Median | Highest |
| --- | --- | --- | --- | --- | --- | --- |
| Exported (2 s hop) | 840 | 11.9 % | 90 | 23 of 30 | 0.027 | 0.993 |
| Live hop (250 ms) | 6,750 | 12.8 % | 92 | 23 of 30 | 0.027 | 0.998 |

Per segment, the alarmed share at the live hop ranged up to 55 % (segment 20).
Segments 17, 18, 25, 26 and 28–30 stayed below 0.5; which activities they held
was not annotated.

## Fast movement and falls

Means of four seeds:

| Fold | Window | Condition | Decisions alarmed | Episodes per hour | Attempt AUC | Recall | Non-falls flagged |
| --- | --- | --- | --- | --- | --- | --- | --- |
| random | 4 s | without | 17.8 % | 152 | 0.943 | 0.92 | 0.22 |
| random | 4 s | with | 16.3 % | 158 | 0.919 | 0.93 | 0.36 |
| random | 4 s | 5× | 9.7 % | 158 | 0.917 | 0.95 | 0.36 |
| random | 6 s | without | 15.2 % | 113 | 0.948 | 0.96 | 0.28 |
| random | 6 s | with | 8.5 % | 105 | 0.948 | 0.96 | 0.25 |
| random | 6 s | 5× | 3.0 % | 75 | 0.945 | 0.95 | 0.24 |
| arifki | 4 s | without | 24.5 % | 158 | 0.904 | 0.96 | 0.49 |
| arifki | 4 s | with | 16.3 % | 149 | 0.879 | 0.94 | 0.45 |
| arifki | 4 s | 5× | 16.9 % | 141 | 0.842 | 0.94 | 0.51 |
| arifki | 6 s | without | 14.6 % | 108 | 0.917 | 0.99 | 0.45 |
| arifki | 6 s | with | 5.7 % | 80 | 0.915 | 0.97 | 0.33 |
| arifki | 6 s | 5× | 3.5 % | 58 | 0.911 | 0.96 | 0.32 |

The published bundle alarmed in 16.8 % of the same decisions (111 episodes per
hour). Against the 4 s recipe without the session, the 6 s 5× models alarmed
less in all eight seed-fold pairs (2.5–5.0 % against 14.9–30.5 %). Their
attempt AUC was higher in five pairs (changes from −0.018 to +0.036), recall
higher in five and lower in three, and the share of non-falls flagged lower in
five, including all four with `arifki` held out. Window AUC was not computed.

## Fit on the training segments

Share of exported windows at 0.5, mean of four seeds. "Training segments" are
the 18 that the other conditions train on; "without" never saw them:

| Fold | Window | Condition | Training segments | Validation | Test |
| --- | --- | --- | --- | --- | --- |
| random | 4 s | without | 14.8 % | 9.5 % | 18.9 % |
| random | 4 s | with | 11.2 % | 10.4 % | 18.5 % |
| random | 4 s | 5× | 6.0 % | 7.9 % | 10.7 % |
| random | 6 s | 5× | 0.5 % | 1.9 % | 3.9 % |
| arifki | 4 s | 5× | 9.3 % | 10.4 % | 18.6 % |
| arifki | 6 s | 5× | 0.3 % | 1.2 % | 4.6 % |

At 4 s, training on a segment hardly lowered its own alarms, so more data or
weight could not help; at 6 s the models separated the movement from falls on
the training segments and kept most of that on held-out segments. A likely
reason is that a 6 s window around a burst also holds what follows it: after
a fall the person stays down, after a jump they move on. This was not tested
directly.

## Split fix

`03_training` filtered its window index to `DURATIONS` before the attempt
split. Every attempt has a 4 s window, so 4 s runs got the split of all
durations, but nine short attempts lack a 6 s window, and with
`DURATIONS = (6,)` 509 of 1,011 attempts kept their share. The first 6 s runs
therefore tested other `random_activity` segments and trained on five of the
4 s test segments; they are set aside (`runs_6s_reshuffled_split.json`). Since
`62c1b88` the split is computed on every exported duration and then filtered;
the rerun 6 s runs share the 4 s assignment of every attempt they hold.

## Limits

- **Six test minutes of one person.** The fast movement in the test share is
  `khaelano`'s, with the other two on the bed; held-out alarm rates move by
  about 11 episodes per hour per episode.
- **Alarms remain.** The 6 s 5× models still raised 5–9 alarm episodes in the
  5.4 test minutes of fast movement.
- **The `random_activity` segments are not annotated** by activity, and the
  session has no video.
- **Later alarms.** A 6 s window ends about 2 s after a 4 s window centred on
  the same burst.
- **Single room** with fixed receiver positions, like every session.
- Participant holdouts of `khaelano`, `akmal` and `rafly` were not run: the
  session holds all three, so it would have to be held out with them.

## Files

| Item | Location |
| --- | --- |
| Scripts and scores | `artifacts/notebooks/diagnostics/20261203-random-activity/`: `score_published.py`, `runs.py`, `score.py`, `dense.py`, `fit.py`; `scores.csv`, `dense.csv`, `fit.csv`, `published_segments.csv` |
| Runs | `runs.json` (48 runs), `runs/`, `notebooks/` in the same folder |
| Set-aside 6 s runs | `runs_6s_reshuffled_split.json` |
