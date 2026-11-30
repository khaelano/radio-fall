# Data layout

| Path | Contents |
| --- | --- |
| `raw/sessions/<id>/` | Recording or paused working folder with `session.log.jsonl`, `protocol.json`, gateway journals and optional camera segments |
| `raw/sessions/<id>.zip` | Sealed format-3 recording in a verified ZIP64 archive |
| `old_raw/sessions-schema2/` | Preserved originals and working folders from migration |
| `annotations/<id>/review.json` | Review and revision history, tracked in Git |
| `interim/` | Reproducible frame tables, review media, sealed working folders and recoverable trash |
| `processed/`, `splits/` | Model-ready datasets and split assignments |
| `experiments/` | Engineering captures and diagnostics |

`raw.dvc` and `old_raw.dvc` track the current and migrated original recordings.
The [dataset format](../docs/dataset-format.md) describes the session, review and
archive contracts. `csi-sessions list` reports the library without opening
hardware. Recordings should be reviewed through the external annotations path.

Historical schema-1 and flat files are in `data/archive/` when available. The
archive and its checksum manifest document the 27 October 2026 cleanup. Use
`tools/processing/prune_data.py` to preview candidates outside the current and
schema-2 layouts. Use **Discard empty** in the app for a paused format-3
session without attempts.
