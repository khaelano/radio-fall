# Notebooks

Run them in order. Each section opens with a line or two; the longer notes follow its
code and output.

| Notebook | Purpose | Needs |
| --- | --- | --- |
| [`01_dataset_overview`](01_dataset_overview.ipynb) | What was recorded: attempts, windows, coverage, example signals | 02's exports |
| [`02_preprocess`](02_preprocess.ipynb) | Recordings to labelled windows | `data/raw/` |
| [`03_csi_training`](03_csi_training.ipynb) | CSI models, training loop and ONNX export | 02, GPU |
| [`04_camera_pose`](04_camera_pose.ipynb) | Camera baseline: poses, models, evaluation, final model | 02, video, GPU |
| [`05_results`](05_results.ipynb) | Thesis results: tables, confusion matrices, errors, selection | finished evaluation |
| [`figures/csi_preprocessing`](figures/csi_preprocessing.ipynb) | Thesis figures of every preprocessing step | 02 |
| [`figures/scenario_comparison`](figures/scenario_comparison.ipynb) | Heatmaps of empty room, standing, non-fall and fall | 02 |

The thesis evaluation is not run from the notebooks' cells one by one:
`tools/thesis/csi_evaluation.py` loads 03's definitions and runs every round, and
`tools/thesis/aggregate.py` writes the tables that 05 shows. See the
[procedure](../docs/thesis-evaluation.md).

Runs are written to `artifacts/notebooks/<name>/<run-id>/` (ignored by Git) and
deployed models to `artifacts/model/` (tracked by DVC). Figures go to
`docs/figures/` (ignored by Git).
