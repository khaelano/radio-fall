# Notebooks

Current notebooks live in `latest/`. Start with the shared exploration and
preprocessing path, then use the dedicated input and training experiments as
needed:

Run history, including metrics, splits, checkpoints, normalizers, and ONNX
exports, lives under `artifacts/notebooks/<notebook-name>/<run-id>/`.
Run history is generated locally. DVC tracks the latest verified ONNX bundles
published to `artifacts/model/<model-name>/`. Recordings and derived datasets
remain in `data/`. See the [data layout](../data/README.md) for the laptop sample.

- `01_exploration.ipynb` explores session data and capture quality.
- `01_01_amplitude_exp.ipynb` and `01_02_phase_exp.ipynb` compare amplitude
  and phase inputs.
- `01_03_amplitude_spectral.ipynb` compares spectrograms of the squared
  difference, the signed difference and the Hampel-filtered amplitude, from
  the arrays staged by `02_preprocess`.
- `01_04_pc_spectrum.ipynb` compares the `pcspec_gru` input of falls,
  transitions and the strongest continuous non-fall moments: 4 s windows
  centred on the main burst, standardized with the published bundle's
  normalizer and passed through the Rust `PcSpectrumFrontEnd`. It trains no
  model and writes nothing.
- `01_05_quiet_floor.ipynb` draws the same burst-centred windows as `01_04`
  with and without the causal quiet floor of the
  [quiet-floor report](../docs/reports/pcspec-quiet-floor-2026-11-26.md):
  the session timeline, the attempt raster, the class-average difference and
  the burst score of both participants. It trains no model and writes nothing.
- `01_06_preprocessing_figures.ipynb` draws, for the thesis, raw amplitude
  heatmaps of one fall and one non-fall (`walk_to_sit`) window, then each step
  of the `pcspec_gru` input: the Hampel filter (on the fall window with the
  most outlier spikes, which recur with one receiver's packet cycle), then, on
  the burst-centred fall window, the signed difference, the per-window
  principal components, their STFT, the sum and logarithm, and the combination
  of receivers, with equation images for the first two steps. It recomputes the Rust front end in NumPy to draw the
  intermediate stages and asserts that the result matches. It writes PNG and
  SVG files to the Git-ignored `docs/figures/preprocessing/`.
- `02_preprocess.ipynb` directly defines dataset selection, filtering, squared
  differences, cue labels, windows, exports, and stage figures. Its
  `EXPORT_VARIANTS` also write alternative signals for the same windows to
  `amplitude_sequence/<rate>hz-<variant>/`; `filtered_amplitude` is the
  Hampel-filtered amplitude without difference or log1p, and
  `tone_mean_log_ratio` is one value per receiver: `log1p(1000 · x)` of the
  mean over tones of the squared log-amplitude change.
  `quiet_floor_squared_difference` is the default signal minus each session's
  per-tone mean over its still samples (`quiet_floor.npy` in each export).
  `lag_stack_squared_difference` holds the squared amplitude change over 1,
  2, 4 and 8 samples per tone (`[time, 4, 980]`), a coarse frequency view;
  it is about 19 GB and off by default.
  Its last step writes `main_bursts.parquet` beside each default export: the
  main motion burst of every fall segment, for burst training labels.
- `03_training.ipynb` runs PyTorch sequence models on CPU or NVIDIA
  CUDA, with independent pilot and full-data training sections. Besides the
  CNN, LSTM, GRU and tone-pool models, it defines the tiny energy models
  (`tiny_tcn1`, `tiny_tcn3`, `tiny_cnn3`), which average the default input
  over tones and receivers inside the model, and `pcspec_gru`, a GRU on the
  STFT power of each window's principal components, which reads the signed
  difference, with an LSTM (`pcspec_lstm`) and a dilated-convolution
  (`pctcn`) variant; all three take an optional `dropout`. Its final cell
  exports available checkpoints to ONNX and verifies logits with ONNX Runtime;
  for the spectrum models it exports only the head and also checks it on the
  Rust front end's features. `tools/thesis/csi_evaluation.py` runs these cells
  for the thesis evaluation ([guide](../docs/thesis-evaluation.md)).
  It also saves each model's per-window test predictions for the comparison.
  `REPRESENTATION` selects the default export or a variant and is recorded in
  the run manifest. A model is copied to `artifacts/model/` only on the
  signal its live family computes: the default, or the signed difference for
  `pcspec_gru`.
  Training inputs come from a GPU segment cache, else the same segment cache
  in RAM (`input_cache_gib`), else a RAM window cache or disk streaming.
  `POSITIVE_LABELS = "burst"` keeps only training and validation fall windows
  whose middle half holds the main burst peak; test windows are unchanged.
  `DATASET_WEIGHTS` weights every training window of a dataset in the loss,
  as `{"random_activity": 5.0}` for the 6 s `pcspec_gru` bundle.
  `HELD_OUT_SESSION` tests on every attempt of one dataset, or of a tuple such
  as `("akmal", "continuous_non_fall")`, instead
  of a random attempt share (`hold_out_dataset`); such runs are evaluation runs
  and are not copied to `artifacts/model/` either. A participant's standing
  session goes with their main session, as in `("akmal", "stand_akmal")`, or
  the participant is not unseen; `random_activity` holds `khaelano`, `akmal`
  and `rafly` at once and goes with each of them. Datasets in `KEEP_SPLIT`
  (default `continuous_non_fall`) keep their random split in a holdout;
  `KEEP_SPLIT = ()` moves their test attempts into training. 04–06 select
  the 03 run by both settings. Prefer it for comparisons:
  random attempt splits are confounded by the equipment-ordered protocol
  ([report](../docs/reports/generalization-2026-11-22.md)).
- `04_wifall.ipynb` and `05_falldefi.ipynb` run the WiFall and FallDeFi
  baselines ([guides](../docs/baselines/)) on the attempt split of a
  `03_training` run: validation attempts join training, and the test attempts
  are the sequence models' test attempts.
- `06_comparison.ipynb` collects the newest default-representation 03 run for
  its `HELD_OUT_SESSION` and the newest 04 and 05 runs fitted on that run's
  split (matched by split hash; set the same `HELD_OUT_SESSION` and `KEEP_SPLIT` in 03–06), and scores every approach on
  its own unit and per attempt (an attempt is predicted a fall when any of its
  units is). `EXTRA_TRAINING_RUNS` adds sequence runs on the same windows and
  attempts, such as a representation variant.
- `06_01_pcspec_cnn_metrics.ipynb` scores `pcspec_gru-4s` and the earlier
  `cnn-4s` from their saved test predictions at the bundles' 0.5 threshold:
  accuracy, precision, recall, F1 and confusion matrices per window and per
  attempt, on the two session holdouts (seed 42 for both, and `pcspec_gru`
  seeds 42–45) and on the published bundles' random split. It trains nothing
  and writes figures and tables to the Git-ignored `docs/figures/evaluation/`
  ([report](../docs/reports/pcspec-cnn-metrics-2026-11-27.md)).
- `07_camera_pose.ipynb` is the camera baseline of the thesis evaluation. It
  runs YOLO11x-pose on every video frame of the `khaelano`, `rafly` and
  `arifki` attempts, the sessions recorded with video, and caches the poses in
  `data/processed/camera_pose/<dataset>/`. It keeps one tracked person per
  frame and resamples the default CSI export's windows at 15 Hz into 62
  per-window normalised pose features (`fall_detection.analysis.camera.features`,
  shared with the live camera detector). It holds out one subject at a time,
  tunes and trains `pose_gru`, `pose_lstm` and `pose_tcn` on 2, 4 and 6 s
  windows with seeds 42–46 and burst labels, and scores attempts at
  threshold 0.5 as the CSI evaluation does; its last section trains and
  exports the selected live model ([guide](../docs/thesis-evaluation.md)).
  Before 12 December it compared two sessions with attempt AUC and calibrated
  rates ([report](../docs/reports/camera-pose-2026-12-01.md)). It needs the
  `pose` extra: `uv sync --extra analysis --extra radio --extra cuda --extra pose`.

Figures that compare the datasets, without running an experiment, live in
`visualization/`. `01_comparison.ipynb` stacks heatmaps of 6 s windows of an
empty room, a person standing still, a non-fall (`walk_to_sit`) and a fall
(`walk_to_fall`), one participant for the last three (`PARTICIPANT`, default
`akmal`; the standing panel is left out for `arifki`, who has no standing
session). The non-fall and the fall are centred on their movement peak
(`EVENT_ANCHOR`). Each heatmap merges the
245 subcarriers of the four receivers into one panel. The notebook draws the raw
amplitude and the Hampel-filtered amplitude on one colour scale, then the raw
amplitude relative to each subcarrier's median in decibels, then the signed
difference between adjacent samples of the raw and of the filtered amplitude,
the latter checked against the `120hz-signed_difference` export. A sixth figure
redraws the raw amplitude with the short receiver gaps linearly interpolated
(at most 0.25 s, as in the WiFall and FallDeFi adaptations), for display only,
followed by an interactive Plotly 3D surface of one receiver's amplitude
difference (`RECEIVER_3D`; Hampel-filtered by default, short gaps interpolated
in the difference itself), also written as a self-contained HTML file. The last
section passes the same windows through the published `pcspec_gru` bundle's
normalizer and the Rust `PcSpectrumFrontEnd` and shows the 83 × 65 STFT input of the
model (mean and maximum log power over receivers), that input relative to
each frequency's median over the window, and an interactive Plotly 3D surface
of it (`PCSPEC_3D`), also written as HTML.
It reads the 120 Hz arrays staged by `02_preprocess` and the signed-difference
export, trains nothing and writes PNG and SVG files to the Git-ignored
`docs/figures/comparison/`.

`SAMPLE = True` in `02_preprocess` and `03_training` limits a run to the Akmal
session (9 November 13:15) and, in training, to 2 s windows with automatic
device choice, so the chain 02 → 06 can be smoke-tested on a laptop. Set it to
`False` for full runs on the training device.

For CPU PyTorch, run `uv sync --inexact --extra analysis --extra train`. For the
CUDA 13.0 wheel on Linux or Windows, use
`uv sync --inexact --extra analysis --extra cuda` instead. The `train` and `cuda`
extras select different PyTorch wheels and cannot be enabled together. Restart the project notebook kernel after switching wheels.
Set `DEVICE = "cuda"` to require an available NVIDIA GPU, or use `"auto"` to
select CUDA when available and CPU otherwise. A compatible NVIDIA GPU and driver
are required for CUDA. The notebook prints and records the device actually used.
Reduce `BATCH_SIZE` for the pilot or the `batch_size` in each model's settings
for a full run if GPU memory is insufficient.

Both the `train` and `cuda` extras include the ONNX export packages (`onnx`,
`onnxruntime`, `onnxscript`). The final notebook
cell writes models, matching training normalizers, and an input/output manifest
under the run’s `onnx/<mode>/<model-name>/` directory and copies the latest
verified bundle to `artifacts/model/<model-name>/`. Inputs are prepared
float32 sequences, with a dynamic batch axis (1–128) and fixed window/feature
dimensions; outputs are fall logits. Preprocessing and normalization are not embedded in the
graphs. The cell verifies batch sizes 1 and 2 against PyTorch before publishing
each model. Set `ONNX_RUN` to an earlier `artifacts/notebooks/03_training/<run-id>/`
to export its matching model bundle. Refresh model versions with
`uv run --no-sync dvc add artifacts/model` after training and exporting.
Export uses `dynamo=True` (the `torch.export`-based exporter), opset 18, and
embedded weights. The `train` extra includes ONNX Script for this exporter.

Experiment procedures and scientific settings live in the notebooks. Shared
readers, native signal operations, alignment primitives, storage, and training
input validation live in `src/fall_detection/` and are tested under `tests/`.
`03_training.ipynb` is the single implementation of the sequence model experiment;
the separate PyTorch command-line trainer has been removed. The phase notebook
also contains the optional burst measurement definition.
These notebooks investigate activity phases and cue-labelled falls;
they do not replace the separate experimental live fall detector.

Exploration and preprocessing use `recording.library.resolve_source` to select
sessions under `data/raw/sessions/`. Analysis derives phases from the session log
and reads raw frame tables under `data/interim/frames/`. Training consumes the
windows generated by preprocessing.

Retired experiment notebooks and their generated outputs have been removed.
Historical model results are summarized in
[`docs/reports/fall-model-pilots.md`](../docs/reports/fall-model-pilots.md).
The detector uses an exported model from `data/models/phase_random20_v1/` when
that local, Git-ignored bundle is available.
