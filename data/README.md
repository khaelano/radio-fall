# Data layout

| Path | Contents |
| --- | --- |
| `raw/sessions/<id>/` | Recording or paused working folder with `session.log.jsonl`, `protocol.json`, gateway journals and optional camera segments |
| `raw/sessions/<id>.zip` | Sealed format-3 recording in a verified ZIP64 archive |
| `old_raw/sessions-schema2/` | Preserved originals and working folders from migration |
| `annotations/<id>/review.json` | Review and revision history, tracked in Git |
| `interim/` | Reproducible frame tables, review media, sealed working folders and recoverable trash |
| `processed/` | Locally generated windows (`amplitude_sequence/`) and poses (`camera_pose/`) |
| `experiments/` | Raw engineering captures and live detector runs |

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

To track a sealed recording, `git pull` first, then add only its archive and
push:

```sh
uv run --no-sync dvc add data/raw/sessions/<id>.zip
uv run --no-sync dvc push -r rtx data/raw.dvc
git commit data/raw.dvc -m "chore(data): track session <id>"
```

DVC adds the archive to the tracked `data/raw` directory and keeps the
archives this checkout does not hold, so a laptop needs only its new
recordings. Do not run `dvc add data/raw` on a partial checkout: it records
only the files present and drops the rest from `data/raw.dvc`. If
`data/raw.dvc` conflicts on pull, keep the remote version and add the archive
again.

DVC also tracks selected raw engineering captures and the deployed models in
`artifacts/model/`. Frame tables, processed
datasets, notebook runs and detector outputs are generated locally. The
[dataset format](../docs/dataset-format.md) describes the session, review and
archive contracts. `csi-sessions list` reports the library without opening hardware.

Use **Discard empty** in the app for a paused session without attempts.
