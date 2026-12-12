# Amplitude preprocessing

[`02_preprocess.ipynb`](../notebooks/02_preprocess.ipynb) turns recorded sessions
into the windows that every model uses. It defines the session selection,
filtering, labels, windows and figures; `analysis/sequence/` provides alignment,
verified reads and atomic writes, and Rust does the decoding and filtering.

## Steps

1. **Select.** Accepted attempts that the review does not exclude.
2. **Align.** Receivers share the transmitter's sequence grid at 120 Hz. Missing
   samples stay NaN and nothing is interpolated. A new attempt, gateway run,
   board reboot or all-receiver gap of 1 s starts a new segment.
3. **Filter.** Centred Hampel filter over 0.5 s, threshold 3 scaled MADs, at least
   five valid samples. It reads future samples, so live windows wait 0.25 s.
4. **Difference.** Between consecutive filtered samples; a difference touching a
   missing sample is missing.
5. **Window.** 2, 4 and 6 s with 50 % overlap. Fall windows are kept when their
   centre lies in the action cue, standing windows when they lie wholly inside
   it. Cues are not measured movement onsets.
6. **Find bursts.** Each fall's strongest motion burst, used to centre training
   and validation falls.

## Outputs

Under `data/processed/amplitude_sequence/`, one folder per dataset:

| Folder | Signal | Used by |
| --- | --- | --- |
| `120hz/` | `log1p` of the squared difference, window index, `main_bursts.parquet`, staged arrays | window index and bursts: both systems |
| `120hz-signed_difference/` | signed difference, same windows | CSI models |

Signals are float32 `[time, receiver, subcarrier]` with NaN for invalid samples
and a separate mask of received packets. Each manifest records the source,
parameters, code hashes and file checksums. Stages are reused only when all of
them match, so editing the notebook or rebuilding the Rust extension makes the
next run recompute everything from the recordings.

Normalization is not part of the export: each training run fits it on its own
training windows.

## Run

```bash
uv run --no-sync jupyter nbconvert --to notebook --execute --inplace \
    --ExecutePreprocessor.timeout=-1 notebooks/02_preprocess.ipynb
```

On 13 December 2026 the cleaned notebook reproduced the existing exports of
`stand_rafly` and `arifki` (240 segments, both folders) with identical checksums,
window indexes and bursts.
