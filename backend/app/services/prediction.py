"""Predictions from a stored analysis."""

from itertools import combinations
from typing import Any

import numpy as np

from app.doe_engine.errors import DOEError
from app.models import Analysis

GRID = 61


def _basis(name: str, categorical: bool, values: np.ndarray, levels: list[str]) -> list[np.ndarray]:
    """Main-effect columns, in the coding and order used by the fitted model."""
    if not categorical:
        return [values.astype(float)]
    last = values == levels[-1]
    return [(values == level).astype(float) - last for level in levels[:-1]]


def predict(analysis: Analysis, settings: dict[str, np.ndarray]) -> np.ndarray:
    """Predict from coded continuous and labelled categorical settings (all the same length).

    Block effects sum to zero, so leaving them out gives the average over blocks.
    """
    coding = analysis.result["coding"]
    model = analysis.request["model"]
    main, squares = [], []
    for name in analysis.data[0]["actual"]:
        levels = list(dict.fromkeys(row["actual"][name] for row in analysis.data))
        columns = _basis(name, name not in coding, settings[name], levels)
        main.append(columns)
        if name in coding and model["type"] == "quadratic":
            squares.append(columns[0] ** 2)
    columns = [column for group in main for column in group]
    if model["include_interactions"]:
        columns += [a * b for left, right in combinations(main, 2) for a in left for b in right]
    columns += squares
    estimates = [row["estimate"] for row in analysis.result["coefficients"]]
    # Coefficients are ordered: intercept, blocks, then the columns built above.
    return estimates[0] + np.column_stack(columns) @ np.array(estimates[-len(columns) :])


def response_surface(
    analysis: Analysis, x: str, y: str, fixed: dict[str, float | str]
) -> dict[str, Any]:
    coding = analysis.result["coding"]
    names = list(analysis.data[0]["actual"])
    if x == y or x not in coding or y not in coding:
        raise DOEError("DOE_INVALID_INPUT", "請選擇兩個不同的連續因子。", x=x, y=y)
    unknown = sorted(set(fixed) - (set(names) - {x, y}))
    if unknown:
        raise DOEError("DOE_INVALID_INPUT", "固定值的因子不正確。", factors=unknown)

    observed = {name: np.array([row["coded"][name] for row in analysis.data]) for name in coding}
    axes = {n: np.linspace(observed[n].min(), observed[n].max(), GRID) for n in (x, y)}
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
            low, high = observed[name].min(), observed[name].max()
            if not low - 1e-9 <= level <= high + 1e-9:
                raise DOEError(
                    "DOE_INVALID_INPUT",
                    "固定值超出試驗範圍。",
                    factor=name,
                    min=center + unit * low,
                    max=center + unit * high,
                )
        else:
            levels = list(dict.fromkeys(row["actual"][name] for row in analysis.data))
            value = level = fixed.get(name, levels[0])
            if value not in levels:
                raise DOEError(
                    "DOE_INVALID_INPUT", "類別因子沒有此水準。", factor=name, levels=levels
                )
        used[name] = value
        settings[name] = np.full(GRID * GRID, level)

    predicted = predict(analysis, settings)
    # Farther from the center than any tested point is extrapolation: leave it blank.
    reach = sum(observed[name] ** 2 for name in coding).max()
    distance = sum(settings[name] ** 2 for name in coding)
    inside = (distance <= reach * (1 + 1e-6)).reshape(GRID, GRID)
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
