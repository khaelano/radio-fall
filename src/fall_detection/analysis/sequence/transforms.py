"""Difference transforms that turn aligned amplitude into the sequence signal.

``signed_difference`` is the input of the CSI models and of the Rust live
detector. ``squared_difference`` gives the default export, whose window index
every other step shares. Both act on one segment at a time and never
difference across a gap.
"""

import numpy as np


def signed_difference(values: np.ndarray) -> np.ndarray:
    """Adjacent sample changes ``A[t] - A[t - 1]`` in one segment.

    Args:
        values: Samples in time order along the first axis.

    Returns:
        The same shape with NaN at the first sample and wherever either
        neighbour is missing.
    """
    result = np.full(values.shape, np.nan, dtype=np.float64)
    result[1:] = values[1:] - values[:-1]
    return result


def squared_difference(values: np.ndarray) -> np.ndarray:
    """Square of adjacent sample changes in one segment, preserving NaN.

    Args:
        values: Samples in time order along the first axis.

    Returns:
        The same shape with NaN at the first sample and wherever either
        neighbour is missing.
    """
    result = np.full_like(values, np.nan)
    result[1:] = np.square(values[1:] - values[:-1])
    return result
