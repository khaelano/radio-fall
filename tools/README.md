# Project tools

Run them from the repository root; each has `--help`.

- **`thesis/`**: the [thesis evaluation](../docs/thesis-evaluation.md).
  `csi_evaluation.py` runs the CSI rounds (`loso`) and the final model (`final`),
  `camera_final.py` the final camera model, `aggregate.py` the tables, confusion
  matrices and selection, `report_analysis.py` and `report_figures.py` the extra
  checks and figures of the evaluation report, `cue_trials.py` the live trials and
  `live_analysis.py` their results. `make_pipeline_figs.py` and
  `make_multipath_fig.py` draw thesis diagrams; `build_draft_odt.py` exports the
  local `draft/` to ODT.
- **`papers/`**: PDF conversion and search of the literature
  ([guide](papers/README.md)).
