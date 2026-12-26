"""Derringer-Suich desirability: 0 is unacceptable, 1 is fully satisfactory."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Goal:
    """What is wanted of one criterion.

    maximize: 0 at `low` rising to 1 at `high`.   minimize: 1 at `low` falling to 0 at `high`.
    target:   1 at `target` falling to 0 at `low` and `high`.
    range:    a hard limit; it never counts towards the overall desirability.
    """

    kind: str
    low: float | None = None
    high: float | None = None
    target: float | None = None
    importance: float = 1.0

    @property
    def is_objective(self) -> bool:
        return self.kind != "range"

    def _raw(self, values: np.ndarray) -> np.ndarray:
        """Desirability before clipping to [0, 1]; negative values say how unacceptable."""
        if self.kind == "maximize":
            return (values - self.low) / (self.high - self.low)
        if self.kind == "minimize":
            return (self.high - values) / (self.high - self.low)
        return np.where(
            values <= self.target,
            (values - self.low) / (self.target - self.low),
            (self.high - values) / (self.high - self.target),
        )

    def desirability(self, values: np.ndarray) -> np.ndarray:
        return np.clip(self._raw(values), 0, 1)

    def shortfall(self, values: np.ndarray) -> np.ndarray:
        return np.maximum(-self._raw(values), 0)

    def violation(self, values: np.ndarray) -> np.ndarray:
        """Relative distance outside a range goal; zero inside."""
        limits = [abs(v) for v in (self.low, self.high) if v is not None]
        scale = max(limits) or 1.0
        result = np.zeros_like(values)
        if self.low is not None:
            result = np.maximum(result, (self.low - values) / scale)
        if self.high is not None:
            result = np.maximum(result, (values - self.high) / scale)
        return result

    def accepts(self, values: np.ndarray) -> np.ndarray:
        """Whether each value meets the hard requirement of the goal."""
        if self.is_objective:
            return self.shortfall(values) == 0
        return self.violation(values) <= 1e-9

    def loss(self, values: np.ndarray) -> np.ndarray:
        """Quantity to minimize when comparing trade-offs."""
        if self.kind == "maximize":
            return -values
        return values if self.kind == "minimize" else np.abs(values - self.target)


def overall(goals: list[Goal], values: np.ndarray) -> np.ndarray:
    """Importance-weighted geometric mean over the objectives. `values` has a column per goal."""
    total = sum(goal.importance for goal in goals if goal.is_objective)
    result = np.ones(len(values))
    for goal, column in zip(goals, values.T, strict=True):
        if goal.is_objective:
            result *= goal.desirability(column) ** (goal.importance / total)
    return result
