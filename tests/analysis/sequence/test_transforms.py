"""Difference transforms on synthetic samples."""

import numpy as np

from fall_detection.analysis.sequence.transforms import (
    signed_difference,
    squared_difference,
)


def test_differences_keep_gaps_and_agree_up_to_the_sign():
    values = np.array([[1.0], [4.0], [np.nan], [2.0], [0.0]])
    signed = signed_difference(values)
    np.testing.assert_array_equal(signed[:, 0], [np.nan, 3, np.nan, np.nan, -2])
    np.testing.assert_array_equal(squared_difference(values), signed**2)
