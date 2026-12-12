# Configuration

- [`radio.json`](radio.json): boards, USB paths, sensing profile and upload
  policy. Every radio command reads it; `--config` selects another file
  ([guide](../docs/radio-configuration.md)).
- [`collection/`](collection/README.md): activity protocols, including the live
  test (`live_test.json`).

Keep credentials, pairing keys and participant identifiers out of these files.
