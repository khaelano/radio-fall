"""Random hyperparameter search shared by the CSI and camera evaluations.

Both systems tune the same three settings with the same budget: the learning
rate (log-uniform), the hidden size or channel count (a choice) and the
dropout (uniform). One seeded draw of configurations is reused for every
model, window length and evaluation round, so each model sees the same
candidates. Every configuration is trained on a round's training attempts and
scored on its validation attempts only; the lowest validation balanced log
loss wins, and ties keep the earlier configuration. The caller trains; this
module only samples, records and chooses.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

SCORE = "validation_balanced_log_loss"
"""Record field holding a configuration's validation score (lower is better)."""


@dataclass(frozen=True)
class SearchSpace:
    """Ranges of the tuned settings.

    Attributes:
        learning_rate: Lower and upper bound, sampled log-uniformly.
        hidden_size: Hidden units or channels, sampled uniformly from the set.
        dropout: Lower and upper bound, sampled uniformly.
    """

    learning_rate: tuple[float, float] = (1e-4, 3e-3)
    hidden_size: tuple[int, ...] = (32, 64, 128)
    dropout: tuple[float, float] = (0.0, 0.5)

    def __post_init__(self) -> None:
        low, high = self.learning_rate
        if not 0 < low < high:
            raise ValueError("Learning-rate bounds must satisfy 0 < low < high")
        if not self.hidden_size or any(size < 1 for size in self.hidden_size):
            raise ValueError("Hidden sizes must be positive")
        low, high = self.dropout
        if not 0 <= low <= high < 1:
            raise ValueError("Dropout bounds must satisfy 0 <= low <= high < 1")

    def describe(self) -> dict[str, Any]:
        """Return the space as JSON-ready text for run manifests."""
        return {
            "learning_rate": {
                "distribution": "log-uniform",
                "low": self.learning_rate[0],
                "high": self.learning_rate[1],
            },
            "hidden_size": {"distribution": "choice", "values": list(self.hidden_size)},
            "dropout": {
                "distribution": "uniform",
                "low": self.dropout[0],
                "high": self.dropout[1],
            },
        }

    def sample(self, count: int, seed: int) -> list[dict[str, Any]]:
        """Draw configurations reproducibly.

        Args:
            count: Number of configurations.
            seed: Seed of the draw; the same seed gives the same list.

        Returns:
            ``count`` dictionaries with ``learning_rate``, ``hidden_size`` and
            ``dropout``, in draw order.

        Raises:
            ValueError: If ``count`` is below one.
        """
        if count < 1:
            raise ValueError("At least one configuration is required")
        rng = np.random.default_rng(seed)
        low, high = (math.log(bound) for bound in self.learning_rate)
        configurations = []
        for _ in range(count):
            learning_rate = math.exp(rng.uniform(low, high))
            hidden_size = int(rng.choice(self.hidden_size))
            dropout = float(rng.uniform(*self.dropout))
            configurations.append(
                {
                    "learning_rate": learning_rate,
                    "hidden_size": hidden_size,
                    "dropout": dropout,
                }
            )
        return configurations


def run_search(
    configurations: Sequence[Mapping[str, Any]],
    train: Callable[[int, Mapping[str, Any]], float],
    *,
    completed: Mapping[int, float] | None = None,
) -> list[dict[str, Any]]:
    """Train every configuration once and record its validation score.

    Args:
        configurations: Output of :meth:`SearchSpace.sample`.
        train: Called with the configuration index and settings; returns the
            validation balanced log loss of the checkpoint it keeps.
        completed: Scores of configurations already trained (by index), which
            are recorded without training again, so a search can resume.

    Returns:
        One record per configuration, in order, with its index, settings and
        score. A non-finite score is recorded as it is.
    """
    completed = completed or {}
    records = []
    for index, configuration in enumerate(configurations):
        score = completed[index] if index in completed else train(index, configuration)
        records.append({"configuration": index, **configuration, SCORE: float(score)})
    return records


def best_configuration(records: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Return the record with the lowest finite validation score.

    Args:
        records: Output of :func:`run_search`.

    Returns:
        The winning record; a tie keeps the lower configuration index.

    Raises:
        ValueError: If no configuration has a finite score.
    """
    finite = [record for record in records if math.isfinite(record[SCORE])]
    if not finite:
        raise ValueError("No configuration reached a finite validation score")
    return dict(
        min(finite, key=lambda record: (record[SCORE], record["configuration"]))
    )
