# Session rewrite verification, 30 November 2026

The format-3 session log preserves the analysis inputs of the migrated
recordings. The comparison ran the old and current `load_analysis_session`
against the corresponding archives. It compared all attempt and phase rows and
hashed the canonical Arrow packets for every attempt and receiver. The only
normalization was the documented spelling of two lifecycle statuses and the
order of receiver lists. All tables matched.

| Source session | Attempts | Attempt-receiver packet tables |
| --- | ---: | ---: |
| `20261104T081805521126Z` | 255 | 1,020 |
| `20261109T131546367822Z` | 246 | 980 |
| `20261109T161519702956Z` | 19 | 76 |
| `20261118T090516246988Z` | 1 | 4 |
| Total | 521 | 2,080 |

Seven archives were converted, including three without attempts. DVC tracks the
current raw set, the converted November 18 collector check, and the preserved
schema-2 originals under `data/old_raw/sessions-schema2/`. The local comparison
log and snapshots are in `data/interim/migration/` and
`data/interim/migration-gate/`. The comparison procedure is in
[`session_migration_gate.py`](../../tools/processing/session_migration_gate.py).

The exploration, amplitude comparison and phase comparison notebooks ran all
code cells on the migrated archives. A 120 Hz smoke run of `02_preprocess`
selected 231 of 246 attempts and 924 receiver views from `20261109T131546367822Z`.
It wrote and reopened the filtered amplitude export. The smoke run used a
separate derived output directory. Its manifest and log are retained under
`data/interim/migration/notebook-verification/`.

## Simulated collection

The tests exercised the real Qt widgets offscreen. They covered library search,
keyboard controls, the performer display fallback, queue revisions, autosave,
undo, conflicting reviews and final camera segment handling. A ten-trial
simulated session was terminated during its sixth trial. The paused folder
retained the earlier journals. Resume recorded the remaining trials in a fresh
radio run and sealed the resulting session. Analysis read ten accepted trials
and an external review of the first attempt.

## Hardware check

The connected USB gateway and all four receivers recorded two three-second
continuous segments with the integrated `/dev/video1` camera at 640×480.
The closed and sealed archive was reopened in the Qt review page, which showed
all four CSI traces and decoded the indexed video. The archive contained 2,177
CSI packets across both attempts and 61 indexed frames in one closed Matroska
segment. Receiver coverage was 76–87% in the first segment and 69–80% in the
second. The second segment logged coverage warnings for `rx-3` and `rx-4` and
was accepted by continuous mode's policy.

A second hardware run used the Qt setup form and recording console offscreen.
It reached **Complete**, sealed through the console, and reopened in Review.
Session `20261130T100838907308Z` contains two accepted segments and 60 indexed
camera frames in a closed video segment. The review showed four receiver traces
and decoded the video at the selected cursor position.

A preceding `/dev/video10` check found the phone loopback without an active
capture feed. The console's readiness check prevented attempts while the camera
retried. The captured hardware archive and the engineering logs are local in
`data/experiments/sessions-rewrite-check/`. These short runs did not evaluate
sustained collection, movement detection, or the phone camera with an active
producer.
