"""Predictions from a stored analysis."""

from itertools import combinations
from typing import Any

import numpy as np

from app.doe_engine.errors import DOEError
from app.models import Analysis

GRID = 61


def _basis(categorical: bool, values: np.ndarray, levels: list[Any]) -> list[np.ndarray]:
    """Main-effect columns, in the coding and order used by the fitted model."""
    if not categorical:
        return [values.astype(float)]
    last = values == levels[-1]
    return [(values == level).astype(float) - last for level in levels[:-1]]


class FittedModel:
    """The regression model of a stored analysis.

    Settings are coded for continuous factors and labels for categorical ones, one array
    per factor. Block effects sum to zero, so predictions are averages over blocks.
    """

    def __init__(self, analysis: Analysis):
        rows = analysis.data
        model = analysis.request["model"]
        self.names: list[str] = list(rows[0]["actual"])
        self.coding: dict[str, dict[str, float]] = analysis.result["coding"]
        self.levels = {
            name: list(dict.fromkeys(row["actual"][name] for row in rows))
            for name in self.names
            if name not in self.coding
        }
        self._quadratic = model["type"] == "quadratic"
        self._interactions = model["include_interactions"]
        summary = analysis.result["summary"]
        self.residual_df: int = summary["residual_df"]
        self.rmse: float = summary["rmse"]

        observed = {
            name: np.array(
                [row["coded" if name in self.coding else "actual"][name] for row in rows]
            )
            for name in self.names
        }
        self.bounds = {
            name: (float(observed[name].min()), float(observed[name].max()))
            for name in self.coding
        }
        # Largest squared distance from the center among the tested points.
        self.reach = float(sum(observed[name] ** 2 for name in self.coding).max())

        columns = self._columns(observed)
        estimates = [row["estimate"] for row in analysis.result["coefficients"]]
        # Coefficients are ordered: intercept, blocks, then the model columns.
        self._blocks = len(estimates) - 1 - columns.shape[1]
        self._estimates = np.array([estimates[0], *estimates[1 + self._blocks :]])
        parts = [np.ones(len(rows))]
        if self._blocks:
            blocks = np.array([row["block"] for row in rows])
            parts += _basis(True, blocks, list(dict.fromkeys(blocks.tolist())))
        matrix = np.column_stack([*parts, columns])
        self._covariance = np.linalg.inv(matrix.T @ matrix)

    def _columns(self, settings: dict[str, np.ndarray]) -> np.ndarray:
        main, squares = [], []
        for name in self.names:
            categorical = name not in self.coding
            columns = _basis(categorical, settings[name], self.levels.get(name, []))
            main.append(columns)
            if self._quadratic and not categorical:
                squares.append(columns[0] ** 2)
        columns = [column for group in main for column in group]
        if self._interactions:
            columns += [a * b for left, right in combinations(main, 2) for a in left for b in right]
        return np.column_stack(columns + squares)

    def predict(self, settings: dict[str, np.ndarray]) -> np.ndarray:
        return self._estimates[0] + self._columns(settings) @ self._estimates[1:]

    def leverage(self, settings: dict[str, np.ndarray]) -> np.ndarray:
        """Variance of the predicted mean, in units of the error variance."""
        x = self._matrix(settings)
        return np.einsum("ij,jk,ik->i", x, self._covariance, x)

    def mean_leverage(self, settings: dict[str, np.ndarray]) -> float:
        """The same for the average prediction over all the given settings."""
        x = self._matrix(settings).mean(axis=0)
        return float(x @ self._covariance @ x)

    def _matrix(self, settings: dict[str, np.ndarray]) -> np.ndarray:
        columns = self._columns(settings)
        n = len(columns)
        return np.column_stack([np.ones(n), np.zeros((n, self._blocks)), columns])


def response_surface(
    analysis: Analysis, x: str, y: str, fixed: dict[str, float | str]
) -> dict[str, Any]:
    model = FittedModel(analysis)
    coding, names = model.coding, model.names
    if x == y or x not in coding or y not in coding:
        raise DOEError("DOE_INVALID_INPUT", "請選擇兩個不同的連續因子。", x=x, y=y)
    unknown = sorted(set(fixed) - (set(names) - {x, y}))
    if unknown:
        raise DOEError("DOE_INVALID_INPUT", "固定值的因子不正確。", factors=unknown)

    axes = {name: np.linspace(*model.bounds[name], GRID) for name in (x, y)}
    grid_x, grid_y = np.meshgrid(axes[x], axes[y])
    settings = {x: grid_x.ravel(), y: grid_y.ravel()}
    used: dict[str, float | str] = {}
    for name in names:
        if name in (x, y):
            continue
        if name in coding:
            center, unit = coding[name]["center"], coding[name]["unit"]
            value = fixed.get(name, center)
            if isinstance(value, str):
                raise DOEError("DOE_INVALID_INPUT", "連續因子的固定值必須是數值。", factor=name)
            level: Any = (value - center) / unit
            low, high = model.bounds[name]
            if not low - 1e-9 <= level <= high + 1e-9:
                raise DOEError(
                    "DOE_INVALID_INPUT",
                    "固定值超出試驗範圍。",
                    factor=name,
                    min=center + unit * low,
                    max=center + unit * high,
                )
        else:
            levels = model.levels[name]
            value = level = fixed.get(name, levels[0])
            if value not in levels:
                raise DOEError(
                    "DOE_INVALID_INPUT", "類別因子沒有此水準。", factor=name, levels=levels
                )
        used[name] = value
        settings[name] = np.full(GRID * GRID, level)

    predicted = model.predict(settings)
    # Farther from the center than any tested point is extrapolation: leave it blank.
    distance = sum(settings[name] ** 2 for name in coding)
    inside = (distance <= model.reach * (1 + 1e-6)).reshape(GRID, GRID)
    values = predicted.reshape(GRID, GRID)
    return {
        "x": (coding[x]["center"] + coding[x]["unit"] * axes[x]).tolist(),
        "y": (coding[y]["center"] + coding[y]["unit"] * axes[y]).tolist(),
        "fixed": used,
        "predicted": [
            [float(v) if ok else None for v, ok in zip(row, mask, strict=True)]
            for row, mask in zip(values, inside, strict=True)
        ],
    }
