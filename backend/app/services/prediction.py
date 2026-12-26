"""Predictions from a stored analysis."""

from itertools import combinations
from typing import Any

import numpy as np

from app.doe_engine.constraints import feasible, parse_constraint
from app.doe_engine.errors import DOEError
from app.doe_engine.scheffe import scheffe_matrix
from app.models import Analysis
from app.services.mixes import find_blend
from app.statistics.regression import DEGREES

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
    `blend` holds the components of a mixture and their total, and None for other designs.
    `process` lists the continuous factors that are not components.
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
        self.blend = blend = find_blend(analysis.result, self.names)
        self.process = [
            name for name in self.coding if blend is None or name not in blend.components
        ]
        self.constraints = [
            parse_constraint(item) for item in analysis.result.get("constraints", [])
        ]
        self._type = model["type"]
        self._crossed: bool = model["include_interactions"]
        chosen = model.get("interactions")
        self._pairs = [
            (i, j)
            for i, j in combinations(range(len(self.names)), 2)
            if model["include_interactions"]
            and (chosen is None or {self.names[i], self.names[j]} in map(set, chosen))
        ]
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
        # Components are limited by their bounds and their sum instead.
        self.reach = (
            float(sum(observed[name] ** 2 for name in self.process).max())
            if self.process
            else float("inf")
        )

        columns = self._columns(observed)
        estimates = [row["estimate"] for row in analysis.result["coefficients"]]
        # Coefficients are ordered: intercept (except in mixtures), blocks, model columns.
        self._intercept = 1 if blend is None else 0
        self._blocks = len(estimates) - self._intercept - columns.shape[1]
        self._estimates = np.array(estimates)
        self._estimates[self._intercept : self._intercept + self._blocks] = 0
        parts = [np.ones((len(rows), self._intercept))]
        if self._blocks:
            blocks = np.array([row["block"] for row in rows])
            parts += _basis(True, blocks, list(dict.fromkeys(blocks.tolist())))
        matrix = np.column_stack([*parts, columns])
        self._covariance = np.linalg.inv(matrix.T @ matrix)

    def _columns(self, settings: dict[str, np.ndarray]) -> np.ndarray:
        if self.blend is not None:
            return self._combined_columns(settings, self.blend.components)
        main, powers = [], []
        for name in self.names:
            categorical = name not in self.coding
            columns = _basis(categorical, settings[name], self.levels.get(name, []))
            main.append(columns)
            if not categorical:
                powers.append(columns[0])
        columns = [column for group in main for column in group]
        columns += [a * b for i, j in self._pairs for a in main[i] for b in main[j]]
        for power in range(2, DEGREES[self._type] + 1):
            columns += [column**power for column in powers]
        return np.column_stack(columns)

    def _combined_columns(
        self, settings: dict[str, np.ndarray], components: list[str]
    ) -> np.ndarray:
        """The same columns as regression.combined_terms."""
        points = np.column_stack([settings[name] for name in components]).astype(float)
        columns = [scheffe_matrix(points, self._type)]
        main = [
            _basis(name not in self.coding, settings[name], self.levels.get(name, []))
            for name in self.names
            if name not in components
        ]
        if self._crossed:
            columns += [points[:, [i]] * np.column_stack(z)
                        for z in main for i in range(len(components))]
            columns += [
                (a * b)[:, None] for u, v in combinations(main, 2) for a in u for b in v
            ]
        else:
            columns += [np.column_stack(z) for z in main]
        if self._type != "linear":
            columns += [(settings[name].astype(float) ** 2)[:, None] for name in self.process]
        return np.column_stack(columns)

    def possible(self, settings: dict[str, np.ndarray]) -> np.ndarray:
        """Whether coded settings meet the design's constraints."""
        used = {name for constraint in self.constraints for name in constraint.terms}
        size = np.shape(next(iter(settings.values())))
        actual = {
            name: self.coding[name]["center"] + self.coding[name]["unit"] * settings[name]
            for name in used
        }
        return np.broadcast_to(feasible(self.constraints, actual, 1e-7), size)

    def predict(self, settings: dict[str, np.ndarray]) -> np.ndarray:
        return self._matrix(settings) @ self._estimates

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
        return np.column_stack(
            [np.ones((n, self._intercept)), np.zeros((n, self._blocks)), columns]
        )


def response_surface(
    analysis: Analysis,
    x: str,
    y: str,
    fixed: dict[str, float | str],
    balance: str | None = None,
) -> dict[str, Any]:
    """Predictions over two factors. In a mixture, `balance` makes up the rest of the total."""
    model = FittedModel(analysis)
    coding, names = model.coding, model.names
    if x == y or x not in coding or y not in coding:
        raise DOEError("DOE_INVALID_INPUT", "請選擇兩個不同的連續因子。", x=x, y=y)
    components = model.blend.components if model.blend else []
    if model.blend is None:
        if balance is not None:
            raise DOEError("DOE_INVALID_INPUT", "只有配方設計可以指定補足總量的成分。")
    else:
        rest = [name for name in components if name not in (x, y)]
        balance = balance or next((name for name in rest if name not in fixed), rest[0])
        if balance not in rest:
            raise DOEError("DOE_INVALID_INPUT", "補足總量的成分不可是橫軸或縱軸。")
    unknown = sorted(set(fixed) - (set(names) - {x, y, balance}))
    if unknown:
        raise DOEError("DOE_INVALID_INPUT", "固定值的因子不正確。", factors=unknown)

    axes = {name: np.linspace(*model.bounds[name], GRID) for name in (x, y)}
    grid_x, grid_y = np.meshgrid(axes[x], axes[y])
    settings = {x: grid_x.ravel(), y: grid_y.ravel()}
    used: dict[str, float | str] = {}
    for name in names:
        if name in (x, y, balance):
            continue
        if name in coding:
            center, unit = coding[name]["center"], coding[name]["unit"]
            average = name in components or bool(model.constraints)
            if average:
                # The average mix of the design, which lies inside its region.
                mean = np.mean([row["coded"][name] for row in analysis.data])
                center += unit * float(mean)
            value = fixed.get(
                name, float(f"{center:.6g}") if average else center
            )
            center = coding[name]["center"]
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

    # Farther from the center than any tested point is extrapolation: leave it blank.
    distance = sum((settings[name] ** 2 for name in model.process), np.zeros(GRID * GRID))
    inside = distance <= model.reach * (1 + 1e-6)
    if balance is not None:
        settings[balance] = 1 - sum(settings[n] for n in components if n != balance)
        low, high = model.bounds[balance]
        inside &= (settings[balance] >= low - 1e-9) & (settings[balance] <= high + 1e-9)
        if not inside.any():
            raise DOEError("DOE_INVALID_INPUT", "固定這些成分後，沒有可行的配方。")
    inside = inside & model.possible(settings)
    if not inside.any():
        raise DOEError("DOE_INVALID_INPUT", "固定這些值後，沒有符合限制的組合。")
    inside = inside.reshape(GRID, GRID)
    predicted = model.predict(settings)
    values = predicted.reshape(GRID, GRID)
    return {
        "x": (coding[x]["center"] + coding[x]["unit"] * axes[x]).tolist(),
        "y": (coding[y]["center"] + coding[y]["unit"] * axes[y]).tolist(),
        "fixed": used,
        "balance": balance,
        "predicted": [
            [float(v) if ok else None for v, ok in zip(row, mask, strict=True)]
            for row, mask in zip(values, inside, strict=True)
        ],
    }
