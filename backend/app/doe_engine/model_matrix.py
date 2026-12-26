"""The regression model of the analysis, applied to a design that is still being planned."""

from collections.abc import Sequence
from typing import Any

import numpy as np

from app.doe_engine.factors import ContinuousFactor, parse_continuous
from app.doe_engine.full_factorial import factor_levels
from app.statistics.regression import DEGREES, FactorData, build_terms


def parse_mixed(factor: dict[str, Any]) -> tuple[ContinuousFactor | None, list[Any] | None]:
    """The scale of a continuous factor (None for categorical), and its levels if it has any."""
    continuous = factor.get("type", "continuous") == "continuous"
    if continuous and factor.get("levels") is None:
        return parse_continuous(factor), None
    levels = factor_levels(factor)
    if not continuous:
        return None, levels
    return ContinuousFactor(factor["name"], levels[0], levels[-1]), levels


def model_matrix(
    names: list[str],
    columns: Sequence[Sequence[Any]],
    categorical: list[bool],
    model: str,
    interactions: bool,
) -> np.ndarray:
    """Coded settings for continuous factors, any labels for categorical ones."""
    factors = [
        FactorData(name, column, kind)
        for name, column, kind in zip(names, columns, categorical, strict=True)
    ]
    terms = build_terms(factors, DEGREES[model], interactions)
    return np.column_stack([np.ones(len(columns[0])), *(term.columns for term in terms)])


def largest_correlation(columns: np.ndarray) -> float:
    if columns.shape[1] < 2:
        return 0.0
    correlation = np.corrcoef(columns, rowvar=False)
    return float(np.abs(correlation - np.eye(len(correlation))).max())


