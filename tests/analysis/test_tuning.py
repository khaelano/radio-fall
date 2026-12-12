"""Random search shared by the CSI and camera evaluations."""

import math

import pytest

from fall_detection.analysis.tuning import (
    SCORE,
    SearchSpace,
    best_configuration,
    run_search,
)


def test_sample_is_reproducible_and_inside_the_space():
    space = SearchSpace()
    first = space.sample(20, seed=42)
    assert first == space.sample(20, seed=42)
    assert first != space.sample(20, seed=43)
    for configuration in first:
        assert 1e-4 <= configuration["learning_rate"] <= 3e-3
        assert configuration["hidden_size"] in (32, 64, 128)
        assert 0 <= configuration["dropout"] <= 0.5


def test_run_search_records_every_configuration_and_resumes():
    configurations = SearchSpace().sample(3, seed=1)
    trained = []

    def train(index, configuration):
        trained.append(index)
        return [0.5, 0.2, 0.2][index]

    records = run_search(configurations, train, completed={0: 0.5})
    assert trained == [1, 2]
    assert [record[SCORE] for record in records] == [0.5, 0.2, 0.2]
    assert records[1]["hidden_size"] == configurations[1]["hidden_size"]
    # A tie keeps the earlier configuration.
    assert best_configuration(records)["configuration"] == 1


def test_best_configuration_skips_non_finite_scores():
    records = [
        {"configuration": 0, SCORE: math.nan},
        {"configuration": 1, SCORE: 0.7},
    ]
    assert best_configuration(records)["configuration"] == 1
    with pytest.raises(ValueError, match="finite"):
        best_configuration([{"configuration": 0, SCORE: math.inf}])


def test_search_space_rejects_invalid_bounds():
    with pytest.raises(ValueError):
        SearchSpace(learning_rate=(1e-3, 1e-4))
    with pytest.raises(ValueError):
        SearchSpace(dropout=(0.0, 1.0))
