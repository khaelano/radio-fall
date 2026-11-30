# Dataset format

`csi-sessions` writes session artifact format 3. The event log records what
happened and the radio journals record what each receiver observed. Analysis
joins those records by capture time and reads corrections from a separate review.

## 1. Where the data lives

```text
data/raw/sessions/<id>/
  session.log.jsonl              append-only session events
  protocol.json                  starting protocol snapshot
  transport/gateway/<run>/       raw envelopes and capture-time mappings
  video/<NNNN>.mkv               optional camera segments
  video/<NNNN>.frames.csv        camera observation times and presentation timestamps
data/raw/sessions/<id>.zip       sealed version-3 ZIP64 archive
data/annotations/<id>/review.json optional external review, schema 2
data/interim/frames/<id>/         reproducible frame tables and verification metadata
data/old_raw/sessions-schema2/   preserved source archives from migration
```

A folder is **recording** while the collector holds the event log lock and
**paused** after the lock is released. A paused folder can be resumed or sealed. A crash can leave an attempt active in
the log. Review bounds it at the last logged time, and resume records its
incomplete outcome before continuing.
Sealing verifies the archive before moving the working folder to
`data/interim/sealed-workdirs/`. If an equivalent folder remains after sealing,
the library lists a single session. If the folder and archive differ, it
reports a conflict. Discard moves an empty paused session to `data/interim/trash/`.

## 2. Session log

Each newline-terminated JSON object has `seq`, `t_ns`, `utc` and `type`. `seq`
starts at 1 and increases by one. `t_ns` is the host monotonic time at event
write and `utc` is an ISO 8601 wall time. Events with actual or scheduled
phase times carry a separate `at_ns`. The writer flushes and synchronizes each
complete event before applying it to the live state. Readers tolerate a torn
final line. On resume the writer backs up the torn bytes and truncates them
before appending. An invalid sequence or earlier corruption is an error.

| Events | Recorded information |
| --- | --- |
| `session_created`, `session_opened`, `session_paused` | Participant, operator, location, mode, input configuration, and run lifecycle |
| `plan_set`, `plan_revised` | Ordered trial snapshots, plan version, reason, and summary of changes |
| `attempt_started`, `phase`, `action_confirmed`, `attempt_ended` | Trial and attempt identity, cued scenario, phase times, operator confirmation, outcome and reason |
| `attempt_quality`, `attempt_decided`, `trial_skipped` | Receiver coverage and warnings, decision, skipped trial |
| `radio_status`, `video_status`, `video_segment`, `note` | Input transitions, camera segments, and operator notes |

The field definitions and replay rules live in
[`recording/events.py`](../src/fall_detection/recording/events.py) and
[`recording/state.py`](../src/fall_detection/recording/state.py). Attempt outcomes
are `completed`, `invalid` or `incomplete`. The decision is `accepted`,
`rejected` or `skipped`. A completed attempt without a decision is `undecided`.

### Protocol revisions made while recording

`protocol.json` records the starting protocol. The log records additions,
removals, edits and changes in order. Resolved trials and the current trial
once it has an attempt form the locked prefix. A trial number is permanent and
can never be reused, so a reorder does not change existing attempt keys such as
`trials/001_walk-to-fall/attempt_01`. Revisions carry their base plan version.
A scenario definition that conflicts with an existing definition gets a new
identity. A saved protocol can reproduce a queue for a later session.

## 3. Radio, video and annotations

The live recorder snapshots the resolved inventory, sensing profile and
gateway transport configuration in `session_created.environment`. The
configuration source is `configs/radio.json` by default or the file passed
with `--config`. Connection paths are host metadata.

The gateway journal is the raw radio record. The same sensing packet can appear
at multiple receivers. Keep each observation for its own receiver. Rust
converts the entire journal to `frames.parquet`, including unassigned frames.
Python selects attempts with the half-open interval
`started_monotonic_ns <= capture_time_ns < ended_monotonic_ns`. It derives
countdown, action and recovery intervals from the log. An action cue and an
operator's confirmation are separate events. Neither measures movement onset.
The typed frame columns are in the [storage specification](storage-layout-spec.md).

Camera segments carry a frame index with presentation timestamps and host
monotonic times before and after each camera read. CSI and video align on this
host time axis. Exposure time is unknown. Converted sessions may retain their
original per-attempt MP4 clips and indexes. See the [video guide](video-recording.md).

The external `review.json` is keyed by session ID and attempt key. It stores
optional metadata overrides, corrected label, inclusion (`unreviewed`, `include`,
`exclude`), quality (`unreviewed`, `good`, `questionable`, `bad`), notes and optional
`onset_ns`/`end_ns`. Saves are atomic and reject a stale revision. A new review
revision changes analysis identity. The frame table can be reused because the
review does not change the journal.

## 4. Reading the dataset

```sh
uv run --no-sync csi-sessions
uv run --no-sync csi-sessions list
uv run --no-sync csi-sessions --review 20261109T131546367822Z
```

```python
from pathlib import Path

from fall_detection.analysis.session_frames import load_analysis_session
from fall_detection.recording.layout import DataPaths
from fall_detection.recording.library import resolve_source

paths = DataPaths(Path("data/raw/sessions"))
session_id = "20261109T131546367822Z"
source = resolve_source(paths.sessions, session_id)
session = load_analysis_session(source, paths.frames(session_id))
key = session.attempts.iloc[0].attempt_key
packets = session.packets(key, "rx-1")
```

Use `session.attempts` and `session.phases` for the annotated tables,
`session.packets()` for one annotated Arrow table, or `session.read_packets()`
for a selected Pandas table. `recording.reader.open_recorded()` replays the log
without converting radio frames. Derived frame tables belong outside `data/raw/`.

## Version-3 session archives

The version-3 ZIP64 container stores the session's logical members and a
manifest with member names, sizes and SHA-256 digests. It supports reading one
member without extracting the rest. The container version is separate from the
artifact format inside it. Use `storage_verify_archive` to verify member
checksums and `storage_extract_archive` to extract a verified archive.

## 5. Migration and versioning

Convert a schema-2 session into a new archive with
`csi-sessions convert-legacy SOURCE DESTINATION`. The converter preserves
attempt keys and radio and video bytes while replacing the old event and attempt
manifests with one log. It publishes the archive after verification. The
30 November 2026 comparison matched the old and new attempt/phase tables and
all 2,080 per-receiver packet tables across 521 attempts in four non-empty
archives. Seven converted archives were published locally. The untouched
source archives, including the November 18 collector check, are tracked by
`data/old_raw.dvc`. See the [verification report](reports/sessions-rewrite-2026-11-30.md).

DVC tracks the raw archives and reusable derived datasets. Use the corresponding
`.dvc` files to identify the data version. Keep original archives, working
recordings and generated parquet and video files out of Git. Older format and
CSV descriptions remain available in this document at commit `e3ca2d6`.

## Derived amplitude sequence exports

### Full-rate amplitude sequence export

`data/processed/amplitude_sequence/120hz/<dataset>/` retains every nominal 120 Hz
transmitter sequence position on a shared four-receiver grid. The signal has
the same float32 `[time, receiver, subcarrier]` log1p squared-difference layout
as the 96 Hz export; invalid values remain NaN. Two masks describe different causes:
`isfinite(signal)` is the transformed-signal validity mask, while the adjacent
`signals/<segment_id>.presence.npy` Boolean `[time, receiver]` array records
whether a receiver packet was observed, including packets with invalid CSI.
The `signals.parquet` ledger includes each presence file and its SHA-256 hash.
Segment sequence metadata retains the uint32 sequence coordinate across rollover.
Two-, four-, and six-second windows contain 240, 480, and 720 samples.

Training selects 96 or 120 Hz through `SAMPLE_RATE` in the preprocessing and
training notebooks. Full-rate batches append four receiver-presence channels after
the normalized values and signal-validity channels. Missing values are set to
zero only in the model batch; the export retains NaN. Each run records source
manifest hashes and uses an attempt-level split with training-only normalization.

### 96 Hz amplitude sequence export

The training export is under
`data/processed/amplitude_sequence/96hz/<dataset>/`. It does not alter the raw
session archive. Each `signals/<segment_id>.npy` is a C-order float32 array
with axes `[time, receiver, subcarrier]`. Receiver order is `rx-1` through
`rx-4`; the 245 subcarriers run from -122 through 122. A finite value is the
current `log1p(squared_difference)` training value. NaN marks an invalid
sample; the loader derives the mask from `isfinite` and replaces invalid values
with zero only when constructing a batch. No separate mask tensor is stored.

`window_index.parquet` has one row per 2, 4, or 6 second window. `segment_id`
and relative `signal` select the NPY file; integer `start` is inclusive and
`stop` is exclusive on its 96 Hz time axis. The row also retains target,
coverage, session, participant, run, trial, attempt, and grouping identifiers.
`segments.parquet` keeps segment provenance. `signals.parquet` records one row
per NPY file with `samples`, `bytes`, and `sha256`. `manifest.json` declares
`amplitude_sequence`, preprocessing provenance, coordinates, counts, and
metadata hashes. Validate the file sizes before loading and compare hashes for
a full integrity audit. The Btrfs `compression=none` property applies only to
new signal files; NPY loading does not depend on Btrfs.

Version-1 sequence exports are no longer supported. Generate current sequence
stores from source sessions using the preprocessing notebook.
