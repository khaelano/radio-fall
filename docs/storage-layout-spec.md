# Radio storage specification

The `radio_storage` crate exposes session members from a folder or ZIP64 archive
and converts the complete radio journal into a typed Parquet frame table.
Session artifact format 3 uses `session.log.jsonl` for metadata and trial state.
The Rust converter reads receiver identity from its first event. Archive version
3 is the version of the container. It can hold recordings from either artifact
format. See the [dataset guide](dataset-format.md).

## 4.3 Resolving a recording and its review

`recording.library.resolve_source(sessions_dir, session_id)` selects the sealed
archive or working folder. `recording.reader.open_recorded` replays the log.
`analysis.session_frames.load_analysis_session` derives attempt and phase tables
with the external review applied. The review file is `review.json` under
`data/annotations/<id>/`. An attempt selects frames in the half-open host capture
time window `[start_ns, end_ns)`. The sample exactly at the end belongs to the
following interval, if any. Capture time, receiver and run identity are retained.

The working folder and a matching archive have the same logical source
fingerprint. `FrameStore.ensure` holds an advisory lock while verifying or
converting the derived data. It uses the conversion manifest to check source
identity, schema version, and table checksums. The table is reused when current.
The session fingerprint used by analysis includes the log and external review.

## Raw layer

### 5.1 Entry framing

**[verified]** [journal.rs](../src/native/radio_core/crates/radio_transport/src/journal.rs#L90-L95)
and [`read_entry`](../src/native/radio_core/crates/radio_transport/src/journal.rs#L158-L176):

| Bytes | Field |
| --- | --- |
| 8 | `arrival_ns`, big-endian: host monotonic time when the envelope was accepted |
| 4 | envelope length `L`, big-endian, at most 1400 |
| `L` | gateway envelope |

A flush precedes every acknowledgement. The reader rejects partial headers and
partial payloads, which is what makes the log crash-tolerant: a torn final entry
is detectable and everything before it is intact.

### 5.2 Envelope, batch and record

**[verified]** [wire.rs](../src/native/radio_core/crates/radio_transport/src/wire.rs#L144-L229).

- **Envelope** (`CGWY`, version 1): 40-byte header holding `run_id` (u64),
  `tx_boot`, `rx_boot`, batch `id` (u32 each), receiver MAC, and payload length;
  then the batch; then a CRC-32 over everything before it. The decoder rejects a
  CRC mismatch.
- **Batch** (`CSIB`, version 1): 60-byte header with record count (1 to 4) and
  ten u32 statistics counters, then each record prefixed by a u16 length.
- **Record** (`CSI1`, version 3): 87-byte header then `n` payload bytes, with
  `n` even and at most 612.

Record header fields **[verified]** from
[`Record::decode`](../src/native/radio_core/crates/radio_transport/src/wire.rs#L44-L104):

| Offset | Size | Field |
| --- | --- | --- |
| 5 | 1 | flags; bit 0 is `first_word_invalid` |
| 10 | 6 | receiver MAC |
| 16 | 6 | transmitter MAC |
| 22 | 4 | `transport_sequence` |
| 26 | 4 | `sequence` |
| 30 | 4 | receiver radio timestamp, microseconds |
| 34 | 1 | `rssi` (i8) |
| 35 | 1 | `noise_floor` (i8) |
| 36 | 15 | `rate`, `sig_mode`, `mcs`, `bandwidth`, `smoothing`, `not_sounding`, `aggregation`, `stbc`, `fec_coding`, `sgi`, `ampdu_cnt`, `channel`, `secondary_channel`, `ant`, `rx_state` (u8 each, in this order) |
| 51 | 2 | `sig_len` |
| 55 | 8 | transmitter enqueue timestamp |
| 63 | 8 | receiver callback timestamp |
| 71 | 16 | radio profile fingerprint (ASCII hex) |
| 87 | `n` | CSI payload |

### 5.3 I/Q convention

**[verified]** The payload is `n` signed bytes in pairs. In each pair the first
byte is the imaginary part and the second is the real part
([radio_signal `iq_scalar`](../src/native/radio_core/crates/radio_signal/src/lib.rs#L12-L23):
`q = p[0]`, `i = p[1]`). The CSV writer emits the bytes unchanged
([`format_csv`](../src/native/radio_core/crates/radio_transport/src/wire.rs#L105-L141)).
The Parquet layer stores the same bytes unchanged and exposes the pairing only
through one documented decode function.

### 5.4 Capture time lives in the run events

**[verified]** on `20261109T161519702956Z`. The journal holds one host arrival
time per envelope (the envelopes there carry two frames each), not a per-frame
capture time. Capture time is written to the run's `events.jsonl` as one
`record` event per frame, with these fields:
`receiver_id`, `receiver_boot_id`, `transmitter_boot_id`, `sequence`,
`capture_host_ns`, `clock_uncertainty_us`, `arrival_ns`, `available_ns`,
`timely`, `rx_radio_us`, `rx_callback_us`, `tx_enqueue_us`,
`native_processing_completed_ns`, and `host_monotonic_ns`.

- Across all 7 runs there are 1,765,508 `record` events and 1,765,508 journal
  frames, and the counts match in every run.
- `capture_host_ns` is unique per receiver within each run. It is an estimate
  and is not always monotone: one run in another archive steps backwards by up
  to about 57 ms after a gap in the November 13 storage migration benchmark. Treat it as
  a column, not as an ordering key.
- Conversion can therefore take capture time from these events and does not need
  to replay the clock model. The record counts matched in all three non-empty
  archives (section 11.6).
- `record` events are about 30 percent of the event log by bytes in a 400,000-line
  sample. The rest (`radio_event` with hex payloads, `queue_event`, `round`,
  and so on) is diagnostic. The full event log is 366 MB stored in this
  archive. Which event kinds the raw archive must keep is
  the November 13 storage migration benchmark.

### 5.4.1 Rust-era journals

**[verified]** in the source and in
[dataset format](dataset-format.md); no Rust-era session exists
locally yet. From 12 November 2026 the Rust session writes every journal. The
directory layout, envelope encoding, and `availability.jsonl` format are
unchanged, but the per-frame `record` events are no longer written. Capture time
is carried by `batch_acceptance` events instead
([acquisition.rs](../src/native/radio_core/crates/radio_transport/src/acquisition.rs#L366-L382)):

| Field | Level | Meaning |
| --- | --- | --- |
| `run`, `transmitter_boot`, `receiver_boot`, `receiver`, `batch` | batch | identity of the envelope |
| `arrival_ns`, `available_ns` | batch | host arrival and acceptance times |
| `clock_uncertainty_us` | batch | clock-mapping uncertainty; added 2026-11-13, null if no reference estimate existed; absent in earlier Rust-era journals |
| `records[].receiver`, `sequence`, `tx_enqueue_us`, `capture_ns` | frame | per-frame capture time |

Each `batch_acceptance` event is written in the same order as its envelope in
`envelopes.bin`, so a reader pairs them one to one (the pattern used by
[feed.rs](../src/native/radio_core/crates/radio_detection/src/feed.rs#L210-L237)).
The Rust era has no `timely`, `native_processing_completed_ns`, or
`rx_callback_us` values in the events. The radio and callback timestamps are
still in the envelope payload. The transport `events.jsonl` also holds
`reference_frame` events (raw relayed frames as hex), `round`, `clock_request`,
`gateway_status`, `round_availability`, `run_resuming`, and `run_interrupted`.

The converter therefore has two event sources, selected per run by the kinds
present: **Python era** (`record` events) and **Rust era** (`batch_acceptance`
events). Frame columns that only one era provides are null in the other
([section 6.1](#61-columns)).

### 5.5 Archive container

**[implemented]** Version-3 archives are ZIP64 files written by
`migrate_archive` ([archive.rs](../src/native/radio_core/crates/radio_storage/src/archive.rs)).

- **Dropped members:** per-receiver `csi.csv`, `radio_timing.csv`,
  `usb_clock_sync.csv`, `gateway_timing.jsonl`, and everything under `tables/`.
  The journals and events determine all of them.
- **Re-encoded members:** `envelopes.bin`, `events.jsonl` and
  `availability.jsonl` under `transport/gateway/<run>/` become stored
  Zstandard frames in members named `<path>.zst`, the convention of the
  collector's compressed streams. The library hides the suffix.
- **Copied members:** everything else (manifests, attempt files, video) is
  copied without recompression.
- **`manifest.json`:** `format`, `version = 3`, `session_id`, the source
  archive's fingerprint, and for every member its stored bytes, logical bytes
  and the SHA-256 of its logical content.
- **Gate:** the destination is renamed into place only after tables converted
  from it equal the tables converted from the source, row for row.
- `verify_archive` re-hashes every member against the manifest and reports
  members missing from either side.

Journal compression level is a parameter (default 9); Deflate against
Zstandard sizes are in the November 13 storage migration benchmark.

## Derived frame table

### 6.1 Columns

**[implemented]** One row per frame per receiver. Rows are never merged,
interpolated, or deduplicated across receivers.

| Column | Type | Null | Meaning |
| --- | --- | --- | --- |
| `run_index` | uint16 | no | order of the run within the session, by first journal arrival |
| `receiver_id` | string | no | session receiver id (`rx-1`) |
| `transmitter_mac` | string | no | MAC of the frame's transmitter; `is_sensing` compares it with the session's transmitter |
| `run_id` | uint64 | legacy | transport run |
| `tx_boot_id` | uint32 | legacy | transmitter boot |
| `rx_boot_id` | uint32 | legacy | receiver boot |
| `sequence` | uint32 | no | transmitter frame sequence |
| `transport_sequence` | uint32 | no | receiver transfer sequence |
| `capture_time_ns` | int64 | legacy | capture time on the host monotonic clock |
| `capture_uncertainty_us` | float32 | era | clock-mapping uncertainty; Python era per frame, Rust era per batch from 2026-11-13, otherwise null |
| `host_arrival_ns` | int64 | no | envelope arrival; legacy `host_receive_monotonic_ns` |
| `rx_radio_us` | uint32 | no | receiver radio timestamp (32-bit, wraps) |
| `tx_enqueue_us` | uint64 | yes | transmitter enqueue timestamp |
| `rx_callback_us` | uint64 | yes | receiver callback timestamp |
| `rssi`, `noise_floor` | int8 | no | |
| `rate`, `sig_mode`, `mcs`, `bandwidth`, `smoothing`, `not_sounding`, `aggregation`, `stbc`, `fec_coding`, `sgi`, `ampdu_cnt`, `channel`, `secondary_channel`, `ant`, `rx_state` | uint8 | no | verbatim header bytes |
| `sig_len` | uint16 | no | |
| `first_word_invalid` | bool | no | flags bit 0 |
| `csi` | fixed-size binary | no | payload bytes, unchanged (section 5.3); variable-length binary when the length differs within a session. The length was 490 bytes in all measured sessions |
| `timely` | bool | era | Python-era `record` events only; null in the Rust era |

"legacy" means the column is null for sessions converted without a journal
(section 8); "era" means it is null when the run's journal era does not provide it
(section 5.4.1). `driver_valid` is `rx_state == 0` and is derived at read time, not
stored. Capture-time columns come from the `record` events (section 5.4).
Fields that are constant within a session (`profile_fingerprint`, bandwidth
settings) are not stored per row; they live in the file metadata and in
`manifest.json`.

There is no `attempt_index` column. Attempts are annotations joined by time
range (section 7.2), so changing a window never requires rewriting frames.

### 6.2 Order, row groups, encodings

**[implemented]**:

- **Order:** run-major journal order. Runs are ordered by their first journal
  arrival (`run_index`); within a run, frames are grouped by receiver in
  receiver-id order, each group in journal order. This equals
  `(run_index, receiver_id, host_arrival_ns, sequence)`, and `verify` checks it.
  `capture_time_ns` is deliberately not an ordering key: it can step backwards
  when the clock reference is re-fitted (section 11.6).
- **Row groups:** at most 10,000 rows, and a group never spans two
  `(run, receiver)` blocks. Statistics are kept per row group, so
  `read_frames` prunes by `receiver_id` and `capture_time_ns`; because capture
  time is only nearly monotone the row filter is always applied as well.
- **Compression:** Zstandard level 3 on every column.
- **Payload as binary, not a list of int8.** Parquet stores int8 as 32-bit
  integers on disk, so the list form relies on dictionary encoding to stay
  small. Binary stores the firmware bytes directly and decodes with one
  `frombuffer`.
- **Encodings:** no dictionary encoding anywhere (measured smaller on this
  data); delta encoding for `sequence`, `transport_sequence`,
  `capture_time_ns`, `host_arrival_ns`, `rx_radio_us`, `tx_enqueue_us` and
  `rx_callback_us`.

### 6.3 File metadata

`conversion.json` records the source fingerprint, schema and converter versions,
frame count, scope, and output file hashes. Conversion uses the whole journal.
Attempt and phase tables are derived in Python from the log. They are not
written as Parquet sidecars.

## Migration and verification

The November 30 migration validated the attempt and phase records and per-receiver
packet tables against the previous analysis loader. See the [verification report](reports/sessions-rewrite-2026-11-30.md).
The November 13 journal and archive benchmarks are retained in the
[earlier migration report](reports/storage-layout-migration-2026-11-13.md).
