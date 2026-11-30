# Data layout

| Path | Contents |
| --- | --- |
| `raw/sessions/<id>/` | Recording or paused working folder with `session.log.jsonl`, `protocol.json`, gateway journals and optional camera segments |
| `raw/sessions/<id>.zip` | Sealed format-3 recording in a verified ZIP64 archive |
| `old_raw/sessions-schema2/` | Preserved originals and working folders from migration |
| `annotations/<id>/review.json` | Review and revision history, tracked in Git |
| `interim/` | Reproducible frame tables, review media, sealed working folders and recoverable trash |
| `processed/`, `splits/` | Locally generated model-ready datasets and split assignments |
| `experiments/` | Raw engineering captures and locally generated diagnostics |

`raw.dvc` and `old_raw.dvc` track the current and preserved original recordings
on the `rtx` remote. On a laptop, pull the Akmal session used by the notebook
sample mode. On RTX, pull the whole current dataset:

```sh
# Laptop
uv run --no-sync dvc pull -r rtx data/raw/sessions/20261109T131546367822Z.zip

# RTX
uv run --no-sync dvc pull -r local data/raw.dvc
```

Pull `data/old_raw.dvc` for migration checks that need the original recordings.
After sealing new recordings on a laptop with a partial dataset, refresh
`data/raw.dvc` from a checkout that has every tracked archive and the new
recordings. DVC snapshots the files present when you run `dvc add data/raw`.

DVC also tracks selected raw engineering captures, published model bundles in
`artifacts/model/`, and retained baseline model files. Frame tables, processed
datasets, notebook runs and detector outputs are generated locally. The
[dataset format](../docs/dataset-format.md) describes the session, review and
archive contracts. `csi-sessions list` reports the library without opening hardware.

Historical schema-1 and flat files are in `data/archive/` when available. The
archive and its checksum manifest document the 27 October 2026 cleanup. Use
`tools/processing/prune_data.py` to preview candidates outside the current and
schema-2 layouts. Use **Discard empty** in the app for a paused format-3
session without attempts.
