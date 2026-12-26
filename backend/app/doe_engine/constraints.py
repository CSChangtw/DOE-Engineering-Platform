"""Linear limits on combinations of factors, e.g. slag + fly ash <= 60.

A constraint is {"terms": {factor: multiplier}, "low": number or None, "high": number or None}
in actual units. A design uses those whose factors it contains; one that also names a factor
left out of the design cannot be checked, which is reported as a warning.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Any

import numpy as np
from scipy.optimize import linprog
from scipy.spatial import HalfspaceIntersection

from app.doe_engine.errors import DOEError
from app.doe_engine.factors import is_number

MAX_CONSTRAINTS = 10
TOLERANCE = 1e-9


def _text(value: float) -> str:
    return f"{value:.6g}"


@dataclass(frozen=True)
class Constraint:
    terms: dict[str, float]
    low: float | None = None
    high: float | None = None

    @property
    def label(self) -> str:
        """For example ``20 ≤ 爐石粉 + 2 × 飛灰 ≤ 60``."""
        text = ""
        for name, factor in self.terms.items():
            size = "" if abs(factor) == 1 else f"{_text(abs(factor))} × "
            sign = ("−" if factor < 0 else "") if not text else (" − " if factor < 0 else " + ")
            text += f"{sign}{size}{name}"
        if self.low is not None and self.high is not None:
            return f"{_text(self.low)} ≤ {text} ≤ {_text(self.high)}"
        return f"{text} ≥ {_text(self.low)}" if self.high is None else f"{text} ≤ {_text(self.high)}"

    def as_dict(self) -> dict[str, Any]:
        return {"terms": self.terms, "low": self.low, "high": self.high, "label": self.label}

    def sides(self) -> list[tuple[dict[str, float], float]]:
        """The same limits as a list of `terms · x <= bound`."""
        found = []
        if self.high is not None:
            found.append((self.terms, self.high))
        if self.low is not None:
            found.append(({name: -x for name, x in self.terms.items()}, -self.low))
        return found

    def holds(self, settings: Mapping[str, Any], tolerance: float = TOLERANCE) -> Any:
        """Whether actual settings (numbers or arrays) meet the limits, but for rounding."""
        parts = [x * np.asarray(settings[name], dtype=float) for name, x in self.terms.items()]
        value = sum(parts)
        slack = tolerance * (sum(np.abs(part) for part in parts) + 1e-300)
        inside = np.ones(np.shape(value), dtype=bool)
        for bound, sign in ((self.high, 1), (self.low, -1)):
            if bound is not None:
                inside &= sign * (value - bound) <= slack + tolerance * abs(bound)
        return inside if inside.shape else bool(inside)


def parse_constraint(data: Mapping[str, Any]) -> Constraint:
    terms, low, high = data.get("terms"), data.get("low"), data.get("high")
    if (
        not isinstance(terms, Mapping)
        or len(terms) < 2
        or not all(is_number(x) and x != 0 for x in terms.values())
    ):
        raise DOEError("DOE_INVALID_INPUT", "限制至少要包含兩個因子，倍數必須是 0 以外的數值。")
    if (low is None and high is None) or not all(is_number(x) for x in (low, high) if x is not None):
        raise DOEError("DOE_INVALID_INPUT", "限制至少需要下限或上限。")
    if low is not None and high is not None and low >= high:
        raise DOEError(
            "DOE_INVALID_INPUT",
            "限制的下限必須小於上限；合計必須等於固定值時，請使用配方設計。",
            low=low, high=high,
        )
    return Constraint({name: float(x) for name, x in terms.items()}, low, high)


def check_against_factors(constraint: Constraint, factors: Sequence[Mapping[str, Any]]) -> None:
    """Refuse a constraint that no design with these factors could use."""
    known = {factor["name"]: factor for factor in factors}
    missing = [name for name in constraint.terms if name not in known]
    if missing:
        raise DOEError("DOE_INVALID_INPUT", "沒有這些因子。", factors=missing)
    kinds = {known[name].get("type", "continuous") for name in constraint.terms}
    if "categorical" in kinds:
        raise DOEError("DOE_INVALID_INPUT", "限制只能使用數值因子，不可包含類別因子。")
    if len(kinds) > 1:
        raise DOEError("DOE_INVALID_INPUT", "配方成分不能與其他因子放在同一個限制。")
    least = most = 0.0
    for name, multiplier in constraint.terms.items():
        levels = known[name].get("levels")
        ends = (
            (min(levels), max(levels)) if levels else (known[name]["low"], known[name]["high"])
        )
        least += min(multiplier * end for end in ends)
        most += max(multiplier * end for end in ends)
    if (constraint.high is not None and least > constraint.high) or (
        constraint.low is not None and most < constraint.low
    ):
        raise DOEError(
            "DOE_INFEASIBLE_DESIGN",
            f"在因子的高低水準內，沒有任何組合符合「{constraint.label}」：計算結果介於 "
            f"{_text(least)} 與 {_text(most)} 之間。",
        )


def select(
    constraints: Sequence[Mapping[str, Any]], names: Sequence[str]
) -> tuple[list[Constraint], list[str]]:
    """The constraints a design with these factors can apply, and warnings about the others."""
    active, warnings = [], []
    for constraint in map(parse_constraint, constraints):
        absent = [name for name in constraint.terms if name not in names]
        if not absent:
            active.append(constraint)
        elif len(absent) < len(constraint.terms):
            warnings.append(
                f"限制「{constraint.label}」含有這次沒有選入的因子{'、'.join(absent)}，"
                "無法檢查；請自行確認固定值不會違反限制。"
            )
    return active, warnings


def feasible(
    constraints: Sequence[Constraint],
    settings: Mapping[str, Any],
    tolerance: float = TOLERANCE,
) -> Any:
    """Whether all constraints hold, for one combination or elementwise for arrays."""
    result: Any = True
    for constraint in constraints:
        result = result & constraint.holds(settings, tolerance)
    return result


def crossings(
    constraints: Sequence[Constraint], names: list[str], free: list[int], axes: list[list[float]]
) -> np.ndarray:
    """Points where the grid of `axes` meets the limits, which is where best designs often lie.

    One free factor is solved for each limit, and two for each pair of limits, with the other
    factors on the grid. The result may lie outside the ranges. Values are in the numbers of
    `axes`; columns not in any constraint are carried along unchanged.
    """
    sides = [
        (np.array([terms.get(name, 0.0) for name in names]), bound)
        for constraint in constraints
        for terms, bound in constraint.sides()
    ]
    found = []
    for size in (1, 2):
        for chosen in combinations(free, size):
            others = [i for i in range(len(names)) if i not in chosen]
            grid = np.zeros((int(np.prod([len(axes[i]) for i in others])), len(names)))
            if others:
                mesh = np.meshgrid(*(axes[i] for i in others), indexing="ij")
                grid[:, others] = np.column_stack([m.ravel() for m in mesh])
            for active in combinations(sides, size):
                matrix = np.array([terms for terms, _ in active])
                square = matrix[:, chosen]
                scale = np.abs(square).max()
                if scale == 0 or abs(np.linalg.det(square / scale)) < 1e-9:
                    continue
                bounds = np.array([bound for _, bound in active])
                points = grid.copy()
                points[:, chosen] = np.linalg.solve(square, (bounds - grid @ matrix.T).T).T
                found.append(points)
    return np.vstack(found) if found else np.empty((0, len(names)))


def polytope_vertices(matrix: np.ndarray, bounds: np.ndarray) -> np.ndarray | None:
    """Corners of {x: matrix · x <= bounds}, or None if the region has no interior."""
    lengths = np.linalg.norm(matrix, axis=1)
    keep = lengths > 1e-12
    if (bounds[~keep] < -1e-12).any():
        return None
    matrix, bounds = matrix[keep] / lengths[keep, None], bounds[keep] / lengths[keep]
    size = matrix.shape[1]
    # The largest ball inside the region gives a point strictly within it.
    ball = linprog(
        np.r_[np.zeros(size), -1],
        A_ub=np.column_stack([matrix, np.ones(len(matrix))]),
        b_ub=bounds,
        bounds=[(None, None)] * size + [(0, None)],
    )
    if not ball.success or ball.x[-1] < 1e-6:
        return None
    corners = HalfspaceIntersection(
        np.column_stack([matrix, -bounds]), ball.x[:-1]
    ).intersections
    _, first = np.unique(np.round(corners, 8), axis=0, return_index=True)
    return corners[first]
