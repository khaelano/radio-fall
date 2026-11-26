# A causal quiet floor for `pcspec_gru`, 26 November 2026

The [energy-inputs report](energy-inputs-2026-11-26.md#causal-quiet-baseline)
screened a causal quiet baseline without training: the mean of the quietest 75 %
of the last 60 s, ending 4 s before the scored moment. It corrected level drift
within `khaelano` but did not make thresholds portable between the two
participants. `pcspec_gru` has no such reference: its per-tone z-score and batch
norm are fixed after training, and its per-window centring removes each tone's
mean, not a quiet level.

This report trains `pcspec_gru` with that baseline applied to its own features
and compares it with the published model on the four session holdouts.

In short:

- **Ranking got worse on average.** Mean attempt AUC fell from 0.903 to 0.867
  over the 16 runs. Testing on `akmal` lost 0.16 [−0.20, −0.13], mostly
  because two of four seeds collapsed (0.52 and 0.71). The only gain, +0.04 on
  `akmal` + continuous, comes mostly from one seed that also failed without the
  floor.
- **Thresholds did not become portable.** The median calibrated threshold
  stayed about 0.83–0.93 on `akmal` and 0.02–0.07 on `khaelano`, and at the
  fixed threshold 0.5 the false-positive rates stayed 0.40–0.57 against
  0.02–0.04.
- **The floor carries little information here.** Its mean moved by about
  0.1 dB within each recording, and it was no higher for falls than for
  transitions.
- **Decision:** `pcspec_gru` stays without a floor. Nothing in the live
  detector or `03_training` changed.

## Model

`pcspec_floor_gru` is `pcspec_gru` with one change. Before the mean and maximum
over receivers, each receiver's log power per frame and bin has that
receiver's quiet floor for the same bin subtracted. The floor
(`quiet_floor.py`):

1. **History frames.** Each recording is laid out as its segments in capture
   order. Only recorded samples count as history, as in the screen; the
   unrecorded time between attempts is missing. Every segment is cut into 4 s
   chunks from its start, plus one chunk ending at its end, and each chunk goes
   through the model's own `spectrum` with the run's normalizer. This gives log
   power per receiver, frame (64 samples, hop 8) and bin.
2. **Causal window.** A window starting at recorded position *g* uses the frames
   of chunks that end at or before *g* and start within the 60 s before *g*. The
   window's own samples never enter its floor, not even through the principal
   axes.
3. **Lowest 75 %.** Frames are ranked by pooled level: mean log power over bins,
   centred per receiver by its median over the history, averaged over
   receivers. The lowest 75 % are kept, and their linear power is averaged per
   receiver and bin. The floor is the log of that mean.
4. **Too little history.** A receiver needs 100 kept frames, about 10 s of
   history. Otherwise it is left out of that window, as a receiver without
   usable frames already is. This affected the first 5–6 windows of each
   recording (24, 24 and 20 window-receivers in `akmal`, `khaelano` and the
   continuous hour).

The floors travel as extra input columns, appended to every batch after the
1,964 the notebook builds. `pcspec_gru` reads only the first 1,960, so both
models were trained in the same notebook execution on the same split,
normalizer and batches.

## Conditions

- **Runs.** Seeds 42–45 × the four session holdouts of the
  [evaluation](pcspec-gru-evaluation-2026-11-26.md): `akmal`, `akmal` +
  continuous, `khaelano`, and `khaelano` with the whole continuous hour in
  training. The settings are those of the published runs: 4 s windows, burst
  labels and the `tonepool_tcn` training settings. They were fixed beforehand,
  and the floor's keep share and history length were taken from the screen,
  not tuned.
- **Reproduction.** The retrained `pcspec_gru` matched the published runs in all
  16 cases: the same attempt AUC and a largest test-score difference of 0.
- **Scores.** Attempt score is the highest window score, as in the
  [principal-component spectrum report](pc-spectrum-2026-11-26.md). Calibration
  uses ten random non-fall attempts and a 0.2 target, 200 draws. Paired 95 %
  intervals resample attempts and compare the mean AUC over seeds. They do not
  cover training randomness, which dominates here.

## Results

`compare_floor.py`. Means over seeds; calibrated rates use ten random movements.

| Test | Model | Attempt AUC (lowest seed) | Action-cue window AUC | Calibrated FPR / recall | Median calibrated threshold | FPR / recall at 0.5 |
| --- | --- | --- | --- | --- | --- | --- |
| `akmal` | `pcspec_gru` | 0.926 (0.881) | 0.889 | 0.26 / 0.90 | 0.93 | 0.51 / 1.00 |
| | with floor | 0.762 (0.523) | 0.782 | 0.26 / 0.58 | 0.93 | 0.57 / 0.98 |
| `akmal` + continuous | `pcspec_gru` | 0.864 (0.684) | 0.864 | 0.25 / 0.77 | 0.84 | 0.46 / 1.00 |
| | with floor | 0.904 (0.853) | 0.874 | 0.24 / 0.85 | 0.83 | 0.40 / 1.00 |
| `khaelano` | `pcspec_gru` | 0.913 (0.901) | 0.833 | 0.22 / 0.84 | 0.07 | 0.03 / 0.56 |
| | with floor | 0.893 (0.875) | 0.840 | 0.22 / 0.80 | 0.04 | 0.04 / 0.48 |
| `khaelano`, all continuous in training | `pcspec_gru` | 0.908 (0.900) | 0.829 | 0.22 / 0.82 | 0.04 | 0.03 / 0.56 |
| | with floor | 0.909 (0.894) | 0.847 | 0.22 / 0.82 | 0.02 | 0.02 / 0.43 |

Floor minus plain, mean attempt AUC over seeds:

| Test | Difference [95 % interval] | Seeds where the floor was higher |
| --- | --- | --- |
| `akmal` | −0.164 [−0.196, −0.132] | 1 of 4 |
| `akmal` + continuous | +0.040 [0.020, 0.062] | 3 of 4 |
| `khaelano` | −0.021 [−0.038, −0.007] | 1 of 4 |
| `khaelano`, all continuous in training | +0.001 [−0.015, 0.017] | 2 of 4 |

Per seed (attempt AUC, plain → floor):

| Test | 42 | 43 | 44 | 45 |
| --- | --- | --- | --- | --- |
| `akmal` | 0.954 → 0.708 | 0.930 → 0.523 | 0.939 → 0.912 | 0.881 → 0.907 |
| `akmal` + continuous | 0.959 → 0.853 | 0.905 → 0.911 | 0.907 → 0.909 | 0.684 → 0.941 |
| `khaelano` | 0.901 → 0.880 | 0.912 → 0.887 | 0.936 → 0.875 | 0.905 → 0.930 |
| `khaelano`, all continuous | 0.922 → 0.900 | 0.900 → 0.916 | 0.907 → 0.927 | 0.903 → 0.894 |

- **The floor made training less stable.** Without it, 15 of 16 runs reached
  0.88; with it, 12 of 16 did. Its two worst runs (0.523 and 0.708, both
  testing on `akmal`) were worse than all plain runs except the failed seed 45
  (0.684), and 0.523 was the worst of all 32. They stopped after 8 and 9
  epochs with the highest validation losses among the floor's `akmal` runs
  (0.339 and 0.193, against 0.128 and 0.134). As with the plain model's seed
  45, validation could have flagged them here.
- **The one gain is mostly one seed.** On `akmal` + continuous, seed 45 rose
  from 0.684 to 0.941. The plain model's seed 45 is the run that failed in the
  evaluation report. Without it, the floor's mean there (0.891) is below the
  plain model's (0.924).
- **Thresholds stayed person-specific.** Calibrated thresholds and the
  uncalibrated operating points kept the gap between the participants that the
  evaluation report found. On `khaelano` the floor lowered the threshold
  further.
- **Idle windows.** On `akmal` + continuous, where the continuous hour is held
  out, the floor flagged 0.4–1.5 % of its windows at 0.5 per run, against
  0.2–2.4 % without it. This is one
  hour of one day; alarm episodes were not computed.

## Why the floor adds little

`floor_check.py`, on seed 42's `khaelano`-holdout normalizer:

| Recording | Mean floor by third of the recording (log power) | Action-centred windows: non-falls / falls |
| --- | --- | --- |
| `khaelano` | 3.885, 3.891, 3.863 | 3.885 / 3.835 |
| `akmal` | 3.930, 3.934, 3.931 | 3.927 / 3.911 |
| continuous hour | 3.732, 3.723, 3.709 | — |

- **Within a recording the floor barely moves.** Its mean over bins changed by
  at most 0.03 in natural-log power (0.1 dB) between thirds. The screen saw
  0.3 dB of drift in `khaelano`'s tone-averaged energy. After the per-window
  principal components, this input seems to carry little of that drift.
  This is an observation, not a tested explanation.
- **Falls do not raise their own floor.** Every fall was recorded after every
  non-fall, so a fall's history is mostly other falls. Even so, the floor of
  fall windows was 0.01–0.05 lower than that of transitions, in all bins and in
  the upper half (bins 17–32).
- **The recordings differ more than their parts.** The continuous hour's floor
  is about 0.2 lower (0.9 dB) than the attempt sessions'. After subtraction its
  windows, all non-falls in training, look relatively louder. Whether that
  shift caused the unstable `akmal` runs was not tested.

## Limits

- Two participants and one room. Every fall came after every non-fall, with the
  mattress in place.
- History is recorded data only. A live detector would also see the time
  between attempts, so its floor would differ.
- One rule was tried: keep 75 % of 60 s, subtracted per receiver and bin before
  pooling. Other placements, such as a floor on the pooled features or one
  given to the GRU as an extra input instead of subtracted, were not tried.
- Four seeds per holdout, and the AUC intervals do not include training
  randomness.

## Files

Under `artifacts/notebooks/diagnostics/20261126-pcspec-quiet-floor/`:

| File | Content |
| --- | --- |
| `quiet_floor.py` | Floor computation, the batch wrapper and the model subclass |
| `floor_holdouts.py`, `floor_runs.json` | Training driver (patches `03_training`) and the 16 run folders |
| `compare_floor.py`, `compare_floor*.csv`, `compare_floor_results.txt` | Per-run results, summary, paired intervals and the reproduction check |
| `floor_check.py`, `floor_check_results.txt` | Floor levels per recording, third and class |

The run folders are under `artifacts/notebooks/03_training/20261126T1439*` to
`20261126T1500*`. Each holds both models.
