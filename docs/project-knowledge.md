# Project knowledge base

Current implementation boundaries, dataset facts and research decisions. Keep
this page brief: link guides and dated reports for detail, and treat open
questions as unimplemented until code or verified evidence resolves them.
Retired approaches (CNN/LSTM/GRU on squared differences, tone-pooled and
motion-energy models, the WiFall and FallDeFi adaptations, phase motion, BLE
transport) were removed on 13 December 2026; their code and reports are in Git
history before that date.

## Pipeline

1. `csi-sessions` records sessions; the gateway journal is the raw radio record.
2. [`02_preprocess`](../notebooks/02_preprocess.ipynb) aligns the four receivers
   at 120 Hz, filters amplitude (Hampel), cuts labelled 2, 4 and 6 s windows and
   writes the default and the signed-difference exports and the main bursts
   ([guide](amplitude-preprocessing.md)).
3. [`03_csi_training`](../notebooks/03_csi_training.ipynb) defines `pcspec_gru`,
   `pcspec_lstm` and `pctcn`; [`04_camera_pose`](../notebooks/04_camera_pose.ipynb)
   defines `pose_gru`, `pose_lstm` and `pose_tcn`.
4. `tools/thesis/` runs the evaluation, selection, final training and live test
   ([procedure](thesis-evaluation.md),
   [offline results](reports/thesis-loso-2026-12-13.md)).
5. `csi-live` and `python -m fall_detection.apps.camera` score live data with the
   selected models: `pcspec_gru` 6 s and `pose_tcn` 6 s.

## Datasets

All sessions come from one room with the same receiver positions (confirmed by
the collector). Transfer between rooms is not a research goal, so a subject
holdout tests a new participant and day in the same room.

| Dataset | Session | Content |
| --- | --- | --- |
| `khaelano` | `20261104T081805521126Z` | 232 accepted attempts, with video |
| `akmal` | `20261109T131546367822Z` | 231 attempts, no video |
| `rafly` | `20261130T113448134833Z` | 232 attempts, with video |
| `arifki` | `20261201T073526508254Z` | 232 attempts; video except 10 falls |
| `empty_room` | `20261202T072431304987Z` | 27 reviewed minutes, nobody present |
| `stand_khaelano` | `20261202T085635556978Z` | 8 trials of standing still |
| `stand_akmal` | `20261202T090017968370Z` | 8 trials of standing still |
| `stand_rafly` | `20261202T090923757467Z` | 8 trials of standing still |

`continuous_non_fall` (`20261109T161519702956Z`, idle hour) and
`random_activity` (`20261203T111937869205Z`, fast non-fall movement by three
participants) are kept as raw recordings but are not used in the thesis.

- **Labels.** Fall windows are centred in the action cue; training and
  validation falls are narrowed to the window holding the attempt's main motion
  burst. Cues are not measured movement onsets.
- **Cue timing changed between sessions.** `rafly` and `arifki` falls had a 1 s
  countdown and 3 s recovery against 5 s in earlier sessions, so timing is
  confounded with class within them
  ([cue timing](reports/cue-timing-2026-12-01.md)).
- **Protocol order confounds random splits.** Every fall follows every non-fall
  and shares the mattress setup. Random attempt splits therefore overstate
  performance; compare on held-out subjects
  ([generalization](reports/generalization-2026-11-22.md)).
- **Standing sessions** belong to their subject in a holdout. Participants moved
  into position during the countdown, so only windows inside the action cue are
  kept ([static sessions](reports/static-sessions-2026-12-02.md)).
- **Receiver gaps.** Each receiver loses a 0.1 s burst about every 0.57 s (about
  18 % of samples), staggered, so all four are complete only about a quarter of
  the time. Missing samples stay masked and are never interpolated.

## Implementation facts

- **Radio.** A C5 transmitter sends 5 GHz sensing packets; four C5 receivers
  upload over scheduled ESP-NOW to a C6 USB gateway. Rust owns acquisition,
  journalling, clock mapping and recovery; Python displays and runs the
  workflow ([native processing](rust-radio-pipeline.md),
  [gateway](espnow-gateway.md), [recovery](automatic-radio-recovery.md)).
  `configs/radio.json` is the only source of transport values.
- **Sessions.** Format 3 keeps trial state in `session.log.jsonl`. Reviews live
  in `data/annotations/` and change the analysis identity, not the recording
  ([dataset format](dataset-format.md)).
- **Spectrum front end.** Per window and receiver, 238 interior tones of the
  signed difference are projected on five principal components; masked STFT power
  summed over the components is pooled over receivers into 65 features per
  frame. It has no trainable parameters. Rust (`radio_signal::pc_spectrum`) and
  PyTorch implement it; ONNX holds only the network after it, because the
  eigendecomposition has no ONNX operator
  ([origin](reports/pc-spectrum-2026-11-26.md),
  [live path](reports/live-pcspec-2026-11-26.md)).
- **Live CSI detection.** 250 ms hop; a window with a receiver below 70 %
  coverage is unknown. On 18 November 35–78 % of windows per session were
  unknown, mainly from `rx-3` and `rx-4`; the cause is undiagnosed. `csi-live`
  still offers an installation calibration, which the thesis does not use.
- **Camera.** Frames are matched by host read-completion time. The camera stood
  elsewhere for `khaelano` than for `rafly`.

## Package organization

`tests/test_architecture.py` enforces the import order; details are in the
[package guide](../src/fall_detection/README.md).

| Package | May import |
| --- | --- |
| `protocol/`, `radio/` | no project package |
| `recording/` | `protocol`, `radio` |
| `analysis/` | `protocol`, `radio`, `recording` |
| `apps/` | all of the above |

## Research rules

- Preserve raw CSI. Record parameters, dataset version, split and seed.
- Claim an improvement only from held-out subjects, with its conditions,
  denominators and limits. With three or four subjects, differences smaller
  than the spread between subjects do not rank models.
- The decision threshold is 0.5, uncalibrated, offline and live.

## Open questions

- How do the selected models perform live on a new subject? The live test is
  pending.
- How does the deployed CSI model react to fast non-fall movement? It was not
  trained on any; an earlier model alarmed on it
  ([random activity](reports/random-activity-2026-12-03.md)).
- Why does the camera flag about 38 % of `khaelano`'s non-falls, against almost
  none for the other subjects? 60 % of these alarms peak outside the action
  cue, and most are confident
  ([evaluation report](reports/thesis-evaluation-report-2026-12-13.md)).
- Why does live coverage of `rx-3` and `rx-4` drop below 70 %?
- How should collection separate falls from the setup, for example non-falls with
  the mattress in place or interleaved trial order?
