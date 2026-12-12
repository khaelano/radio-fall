# Radio fall detection

Bachelor's thesis project: detecting falls from Wi-Fi channel state
information (CSI) recorded with ESP32-C5 radios. Three desktop commands cover
the daily work:

| Command | Use it to |
| --- | --- |
| `csi-radio` | check that the radio boards are connected and configured |
| `csi-live` | watch live CSI and, optionally, detect falls with a trained model |
| `csi-sessions` | record new collection sessions and review recorded ones |

The hardware: a C5 transmitter sends 5 GHz sensing packets to four C5
receivers; the receivers upload over 2.4 GHz ESP-NOW to a C6 gateway, which is
the only board plugged into the laptop.

```text
C5 transmitter ──5 GHz──> 4 × C5 receiver ──ESP-NOW──> C6 gateway ──USB──> laptop
```

## Install

You need [uv](https://docs.astral.sh/uv/) and a Rust toolchain (1.92 or newer);
the Rust part is compiled during installation. Choose what to install:

| To | Run |
| --- | --- |
| use the three commands | `uv sync --extra radio` |
| also detect falls live | `uv sync --extra radio --extra detect` |
| also run the analysis notebooks (NVIDIA GPU) | `uv sync --extra analysis --extra radio --extra cuda` |
| also run the camera baseline | `uv sync --extra analysis --extra radio --extra cuda --extra pose` |

`uv sync` installs exactly the extras you list, so name all of them each time.

The `rtx` DVC remote stores the full recording dataset and trained models.
On a laptop, pull the sample used by the notebooks:

```sh
uv run --no-sync dvc pull -r rtx data/raw/sessions/20261109T131546367822Z.zip
uv run --no-sync dvc pull -r rtx artifacts/model.dvc
```

On RTX, pull all current sessions with
`uv run --no-sync dvc pull -r local data/raw.dvc`. See the
[data layout](data/README.md) for tracking new recordings from a laptop,
preserved originals and generated data.

## Use it

The boards listed in [`configs/radio.json`](configs/radio.json) are already
set up. Plug the C6 gateway into the laptop, and power the transmitter, its
companion C6 relay and the four receivers.

### 1. Check the radios

```sh
uv run csi-radio
```

It lists every configured board, shows which ones are connected and whether
they store the current settings, and ends with what to do next. If it tells
you to, run `uv run csi-radio provision` and follow the prompts.

### 2. Watch live data and detect falls

```sh
uv run csi-live
```

The window opens on the live CSI plots. To detect falls, open the **Model**
menu in the toolbar, tick a model (`pcspec_gru-6s` is the default choice)
and press **Start detection**. Choose **None — view live data only** and press
**Switch to live view** to go back. See the
[detector guide](docs/live-fall-detection.md).

### 3. Record a session

```sh
uv run csi-sessions
```

1. Press **New session**, select the protocol and scenario blocks, enter a
   participant ID, and choose an optional camera.
2. Use **Performer screen** for a separate display. In the console press
   **Start trial**, then **Confirm action** after the movement, and **Accept**,
   **Retry**, or **Skip** when the review appears.
3. Use **Edit queue** between attempts to adjust the remaining trials.
4. Close the console to pause. If the plan is complete, the app offers to seal
   the session as a verified ZIP archive. Choose **Resume** for a paused session.

### 4. Review a session

Choose **Review** in the library and select an attempt. Move the cursor across
CSI, coverage, RSSI and video on a shared timeline. Review labels, inclusion,
quality, movement marks and notes autosave to `data/annotations/<id>/review.json`.

### Without hardware

```sh
uv run csi-radio check                 # validate configs/radio.json
uv run csi-sessions                    # browse and review recorded sessions
uv run csi-sessions --simulate --sessions-dir /tmp/csi-demo/sessions
uv run dvc pull data/experiments/detector/native-capture-20261112-c.dvc
uv run csi-live --backend cpu \
  --replay-capture data/experiments/detector/native-capture-20261112-c
```

The last command replays a recorded capture through the detector. Use
`--backend cpu` on machines without an AMD GPU.

Every command accepts `--help` with examples, `--config <file>` for another
radio setup and `--gateway-port <path>` for another USB path.

## Where things are

| Path | Contents |
| --- | --- |
| `configs/radio.json` | radio boards, sensing settings and USB ports |
| `configs/collection/` | collection protocols (`fall_simple.json` is the default) |
| `data/raw/sessions/` | recorded sessions (DVC) |
| `data/annotations/` | session reviews (Git) |
| `artifacts/model/` | trained models used for live detection (DVC) |
| `notebooks/` | preprocessing, training, camera baseline and results |
| `tools/thesis/` | thesis evaluation, live test and figures |
| `src/fall_detection/` | Python package: the commands, collection and analysis |
| `src/native/radio_core/` | Rust: radio acquisition, signal processing, live inference |
| `src/firmware/radio/` | ESP-IDF firmware for the boards |
| `docs/` | guides and dated reports ([index](docs/README.md)) |

## More guides

- **Changing radio settings** (channel, boards, ports):
  [radio configuration](docs/radio-configuration.md).
- **New boards or firmware** (ESP-IDF 6.1 or newer):
  [gateway build and provisioning](docs/espnow-gateway.md),
  [relay pairing](docs/uart-transmitter-relay.md),
  [firmware notes](src/firmware/radio/README.md).
- **Recording**: [collection guide](src/fall_detection/recording/README.md),
  [protocols](configs/collection/README.md),
  [video recording](docs/video-recording.md).
- **Detection**: [live detector guide](docs/live-fall-detection.md).
- **Data**: [dataset format](docs/dataset-format.md).
- **Analysis and training**: [notebooks](notebooks/README.md), in order, and the
  [thesis evaluation](docs/thesis-evaluation.md) with its
  [results](docs/reports/thesis-loso-2026-12-13.md).
- **Current state and open questions**: [project knowledge](docs/project-knowledge.md).

## Development

```sh
uv run pytest -q                       # full test suite
uv run ruff format <files>             # format
uv run ruff check <files>              # lint
```

Contribution rules are in [`CONTRIBUTING.md`](CONTRIBUTING.md); the Rust workspace is
described in [native processing](docs/rust-radio-pipeline.md).

## Limitations

- Offline, on held-out subjects, the CSI model reached 0.84 accuracy and the
  camera model 0.91, in one room with three or four subjects. Live accuracy and
  alarm latency have not been measured yet.
- Gateway throughput and four-receiver coverage need further hardware
  qualification at the intended placements.
- The combined `csi-live` and `csi-sessions` windows and protocol editing are
  tested offline; they have not yet been used with the radio hardware.

## License

The code is under the [MIT License](LICENSE). The optional camera baseline uses
Ultralytics YOLO and its pose weights, which are not covered by it: Ultralytics
licenses them under AGPL-3.0.
