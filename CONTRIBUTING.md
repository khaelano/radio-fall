# Contributing

## Setup and checks

```sh
uv sync --extra analysis --extra radio --extra cuda   # NVIDIA GPU machine
uv run --no-sync ruff format <files>                  # Python and notebooks
uv run --no-sync ruff check <files>
uv run --no-sync pytest                               # full suite before a commit
cargo test --manifest-path src/native/radio_core/Cargo.toml --workspace
```

`uv sync` installs exactly the extras you name; `--no-sync` keeps `uv run` from
changing them. After editing Rust, add
`--reinstall-package radio-fall-detection` to the sync.

## Code

- PEP 8; type hints and Google-style docstrings on public functions.
- Tests are deterministic and offline, named `test_<module>.py` and
  `test_<function>_<scenario>`.
- `tests/test_architecture.py` enforces the package import order.
- `tools/thesis/` runs notebook cells by ID, so keep the cell IDs in
  `notebooks/03_csi_training.ipynb` and `notebooks/04_camera_pose.ipynb`.
- Use Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`).

## Data and results

- Never change raw recordings; write derived files only. Large files go to DVC,
  not Git ([data layout](data/README.md)).
- Fix random seeds and record dataset versions. Report results with their
  conditions and limits, and compare on held-out subjects.
- Update [project knowledge](docs/project-knowledge.md) when a fact in it changes.

## Thesis text

Drafts use Pandoc citations with exact Zotero keys (`[@key]`); see
[Zotero](docs/zotero.md).
