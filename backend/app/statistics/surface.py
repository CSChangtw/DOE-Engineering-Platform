"""Reading a fitted surface: where it peaks, and which way it improves.

Both work in coded units and are averages over categorical factors and blocks.
"""

from collections.abc import Sequence
from itertools import combinations
from typing import Any

import numpy as np

from app.doe_engine.constraints import feasible, parse_constraint
from app.statistics.significance import is_significant

STEPS = 6
STEP = 0.5
_FLAT = 0.05


def _polynomial(
    result: dict[str, Any], observations: list[dict[str, Any]]
) -> tuple[list[str], float, np.ndarray, np.ndarray] | None:
    """Intercept, slopes and the symmetric matrix of second-order coefficients.

    None when a continuous factor interacts with a categorical one: each category then has
    its own surface.
    """
    names = list(observations[0]["actual"])
    numeric = [name for name in names if name in result["coding"]]
    terms = set(result["terms"])
    for a, b in combinations(names, 2):
        if f"{a}×{b}" in terms and (a in numeric) != (b in numeric):
            return None
    estimates = {row["term"]: row["estimate"] for row in result["coefficients"]}
    slopes = np.array([estimates[name] for name in numeric])
    second = np.zeros((len(numeric), len(numeric)))
    for i, name in enumerate(numeric):
        second[i, i] = estimates.get(f"{name}²", 0)
        for j in range(i + 1, len(numeric)):
            second[i, j] = second[j, i] = estimates.get(f"{name}×{numeric[j]}", 0) / 2
    return numeric, estimates["截距"], slopes, second


def _actual(result: dict[str, Any], names: list[str], coded: np.ndarray) -> dict[str, float]:
    coding = result["coding"]
    return {
        name: float(f"{coding[name]['center'] + coding[name]['unit'] * x:.10g}")
        for name, x in zip(names, coded, strict=True)
    }


def canonical_analysis(
    result: dict[str, Any],
    observations: list[dict[str, Any]],
    constraints: Sequence[dict[str, Any]] = (),
) -> dict[str, Any] | None:
    """Stationary point and curvatures of a second-order model."""
    surface = _polynomial(result, observations)
    if surface is None or len(surface[0]) < 2:
        return None
    names, intercept, slopes, second = surface
    values, vectors = np.linalg.eigh(second)
    largest = np.abs(values).max()
    if largest == 0 or np.abs(values).min() < 1e-9 * largest:
        return None
    point = np.linalg.solve(-2 * second, slopes)
    tested = np.array([[row["coded"][name] for name in names] for row in observations])
    inside = bool(
        (point >= tested.min(axis=0) - 1e-9).all()
        and (point <= tested.max(axis=0) + 1e-9).all()
        and (point**2).sum() <= (tested**2).sum(axis=1).max() + 1e-9
        and feasible([parse_constraint(c) for c in constraints], _actual(result, names, point))
    )
    curved = values[np.abs(values) >= _FLAT * largest]
    return {
        "nature": "maximum" if (values < 0).all() else "minimum" if (values > 0).all()
        else "saddle",
        # Nearly flat along some direction: many settings do about equally well.
        "ridge": len(curved) < len(values),
        "inside": inside,
        "coded": dict(zip(names, point.tolist(), strict=True)),
        "settings": _actual(result, names, point),
        "predicted": float(intercept + slopes @ point / 2),
        "axes": [
            {
                "eigenvalue": float(value),
                "direction": dict(zip(names, vector.tolist(), strict=True)),
            }
            for value, vector in zip(values, vectors.T * np.sign(vectors.sum(axis=0) + 1e-12),
                                     strict=True)
        ],
    }


def steepest_path(
    result: dict[str, Any],
    observations: list[dict[str, Any]],
    factors: list[dict[str, Any]],
    constraints: Sequence[dict[str, Any]] = (),
) -> dict[str, Any] | None:
    """Settings along the steepest ascent and descent of a first-order model.

    Each step moves the most influential factor by half a coded unit. A path stops before
    leaving a factor's stated limits, breaking a constraint, or turning an amount negative that was tested from zero up.
    """
    surface = _polynomial(result, observations)
    if surface is None or not surface[0]:
        return None
    names, intercept, slopes, second = surface
    strongest = int(np.argmax(np.abs(slopes)))
    if slopes[strongest] == 0:
        return None
    limits = {}
    for factor in factors:
        name, bottom = factor["name"], factor.get("limit_min")
        if name in names and bottom is None:
            smallest = min(row.get("planned", row)["actual"][name] for row in observations)
            bottom = 0 if smallest >= 0 else None
        limits[name] = bottom, factor.get("limit_max")
    tested = np.array([[row["coded"][name] for name in names] for row in observations])
    low, high = tested.min(axis=0) - 1e-9, tested.max(axis=0) + 1e-9
    direction = slopes / abs(slopes[strongest])
    limited = [parse_constraint(c) for c in constraints]
    if not feasible(limited, _actual(result, names, np.zeros(len(names)))):
        return None  # The path would start from a combination that cannot be made.

    def walk(sign: int) -> list[dict[str, Any]]:
        points = []
        for step in range(STEPS + 1):
            coded = sign * step * STEP * direction
            settings = _actual(result, names, coded)
            for name, value in settings.items():
                bottom, top = limits[name]
                if (bottom is not None and value < bottom) or (top is not None and value > top):
                    return points
            if not feasible(limited, settings):
                return points
            points.append(
                {
                    "settings": settings,
                    "predicted": float(intercept + slopes @ coded + coded @ second @ coded),
                    "inside": bool((coded >= low).all() and (coded <= high).all()),
                }
            )
        return points

    p_values = {row["term"]: row["p"] for row in result["coefficients"]}
    return {
        "base_factor": names[strongest],
        "significant": any(is_significant(p_values[name]) for name in names),
        "ascent": walk(1),
        "descent": walk(-1),
    }
