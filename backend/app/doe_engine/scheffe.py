"""Scheffé models for mixtures. They have no intercept, because the components sum to one."""

from itertools import combinations

import numpy as np

SCHEFFE_MODELS = {"linear": 1, "quadratic": 2, "special_cubic": 3}


def scheffe_terms(components: int, model: str) -> list[tuple[int, ...]]:
    """Component indices multiplied together in each term: x1, x2, ..., x1x2, ..., x1x2x3."""
    return [
        term
        for size in range(1, SCHEFFE_MODELS[model] + 1)
        for term in combinations(range(components), size)
    ]


def scheffe_matrix(points: np.ndarray, model: str) -> np.ndarray:
    return np.column_stack(
        [points[:, list(term)].prod(axis=1) for term in scheffe_terms(points.shape[1], model)]
    )
