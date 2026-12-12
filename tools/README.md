# Project tools

Run tools from the repository root. Generated indexes, profiles, plots, and
experiment outputs belong in ignored local data directories.

```text
tools/
├── papers/       literature conversion, catalog, and retrieval
├── processing/  dataset processing, migration, benchmarks, and inspection
├── thesis/       thesis evaluation drivers and the local ODT draft exporter
└── radio/        host access point setup and diagnostics
```

## Papers and retrieval

- See the [local library setup and catalog schema](papers/README.md).
- `tools/papers/pdf2md.py` converts PDFs into `resources/Papers/md/`.
- `tools/papers/rag.py` indexes and searches those Markdown files using
  `tools/papers/index.json`. Rebuild its ignored `.rag-index/` with
  `python3 tools/papers/rag.py index`.

## Processing and inspection

- `tools/processing/prune_data.py` previews local cleanup candidates;
  `--apply` removes only the paths it reports.
- Session archives are written, migrated, verified and extracted by the Rust
  `radio_storage` library (`radio_storage` CLI: `convert`, `verify`, `migrate`,
  `verify-archive`; Python: `fall_detection._radio_native.storage_*`).
- `benchmark_*.py` measure offline amplitude preprocessing. Sequence model
  training is defined in `notebooks/latest/03_training.ipynb`. Live radio and
  detector runtime checks are Rust examples in `radio_detection`; the earlier
  Python live-detector and radio-pipeline tools were removed with the Python
  acquisition path.

## Thesis evaluation

See [thesis evaluation](../docs/thesis-evaluation.md) for the procedure.

- `tools/thesis/csi_evaluation.py` runs the CSI leave-one-subject-out
  evaluation with tuning (`loso`) and trains and exports the selected model
  (`final`), using `03_training`'s cells.
- `tools/thesis/camera_final.py` trains and exports the selected camera model
  from `07_camera_pose` without repeating its campaign.
- `tools/thesis/aggregate.py` recomputes both systems' runs at threshold 0.5,
  aggregates them per subject, draws confusion matrices and selects a model.
- `tools/thesis/cue_trials.py` cues the 24 live-test trials and writes their
  markers to both detectors' run directories.
- `tools/thesis/live_analysis.py` scores the live test per trial, with CSI
  latency and per-receiver delivery.

## Other utilities

- `tools/thesis/build_draft_odt.py` creates a local ODT export from Pandoc
  Markdown in the ignored `draft/` directory.
- `tools/radio/csi_ap.sh` and `test-hostapd-coexist.conf` support local radio
  diagnostics.
- `tools/radio/grant_timing.py` is the conservative ESP-NOW grant-timing model
  used by the dated report `docs/reports/espnow-bulk-timing-2026-11-02.md`. It
  is stdlib-only, produces no CSI or RF evidence, and is loaded by
  `tests/radio/test_timing_simulation.py`.

Read each tool's help and the matching guide in `docs/` before migrating or
pruning local data.
