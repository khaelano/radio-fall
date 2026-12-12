"""Train and export the selected camera model from ``07_camera_pose``.

Executes the notebook without its leave-one-subject-out section: the cells that
prepare poses, features and splits and define the models run as they are, then
the last section trains the selected model on every filmed attempt and exports
it to ``artifacts/model/camera/``. The bundle's ``source_run`` names the
campaign run whose selection it follows, and the executed copy of the notebook
is saved in that run's directory.

Run from the repository root::

    uv run --no-sync python tools/thesis/camera_final.py \
        --run artifacts/notebooks/07_camera_pose/<run> --model pose_tcn --window 6
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import nbformat
from nbclient import NotebookClient

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "notebooks/latest/07_camera_pose.ipynb"
LOSO_CELLS = ("e767830c", "38cca348")
FINAL_CELL = "939f3dbd"
MODELS = ("pose_gru", "pose_lstm", "pose_tcn")


def final_notebook(run: Path, model: str, window: int) -> nbformat.NotebookNode:
    """The notebook with the campaign replaced by its finished run."""
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    identifiers = [cell.get("id") for cell in notebook.cells]
    if any(identifiers.count(name) != 1 for name in (*LOSO_CELLS, FINAL_CELL)):
        raise SystemExit("07_camera_pose's cells changed; update this driver")
    cells = []
    for cell in notebook.cells:
        if cell.get("id") == LOSO_CELLS[0]:
            cell.source = f"RUN = Path({str(run)!r})  # finished campaign run"
        elif cell.get("id") in LOSO_CELLS:
            continue
        elif cell.get("id") == FINAL_CELL:
            lines = cell.source.splitlines()
            settings = [i for i, s in enumerate(lines) if s.startswith("FINAL_MODEL =")]
            if len(settings) != 1:
                raise SystemExit("FINAL_MODEL is not set once; update this driver")
            lines[settings[0]] = f"FINAL_MODEL = ({model!r}, {window})"
            cell.source = "\n".join(lines)
        cells.append(cell)
    notebook.cells = cells
    return notebook


def main() -> None:
    """Train one model and window and save the executed notebook."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--run", type=Path, required=True, help="campaign run")
    parser.add_argument("--model", choices=MODELS, required=True)
    parser.add_argument("--window", type=int, choices=(2, 4, 6), required=True)
    args = parser.parse_args()
    run = args.run.resolve()
    if not (run / "runs.csv").is_file():
        parser.error(f"{run} is not a finished camera run")
    os.environ.pop("CAMERA_SMOKE", None)  # a final model is never a smoke run
    notebook = final_notebook(run, args.model, args.window)
    output = run / f"final-{args.model}-{args.window}s.ipynb"
    try:
        NotebookClient(
            notebook,
            timeout=None,
            kernel_name="python3",
            resources={"metadata": {"path": str(NOTEBOOK.parent)}},
        ).execute()
    finally:
        nbformat.write(notebook, output)
    print("Executed notebook:", output)


if __name__ == "__main__":
    main()
