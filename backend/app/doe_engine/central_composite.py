"""D10 central composite design for 2 to 8 continuous factors.

The design is a two-level factorial (or a resolution V or higher fraction),
two axial points per factor at distance alpha, and center points.
"""

from itertools import product
from math import prod, sqrt
from typing import Any

import numpy as np

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.diagnostics import quadratic_diagnostics
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import ContinuousFactor, check_names, is_number, parse_continuous
from app.doe_engine.options import check_known, check_size, get_choice, get_int

# Largest named distance is 4 (rotatable, 8 factors); anything far beyond is a mistake.
MAX_ALPHA = 10

# (factor count, p) -> base factors multiplied together to give each added factor.
# Every 2^(k-p) fraction here has resolution V or higher, so no main effect or
# two-factor interaction is aliased with another.
_GENERATORS = {
    (5, 1): [(0, 1, 2, 3)],
    (6, 1): [(0, 1, 2, 3, 4)],
    (7, 1): [(0, 1, 2, 3, 4, 5)],
    (8, 1): [(0, 1, 2, 3, 4, 5, 6)],
    (8, 2): [(0, 1, 2, 3), (0, 1, 4, 5)],
}


def factorial_points(k: int, fraction: int) -> list[tuple[int, ...]]:
    generators = _GENERATORS[(k, fraction)] if fraction else []
    return [
        (*base, *(prod(base[i] for i in word) for word in generators))
        for base in product((-1, 1), repeat=k - fraction)
    ]


def _axial_distance(option: Any, k: int, factorial_runs: int) -> float:
    if option == "rotatable":
        return factorial_runs**0.25
    if option == "spherical":
        return sqrt(k)
    if option == "face":
        return 1.0
    if is_number(option) and 0 < option <= MAX_ALPHA:
        return float(option)
    raise DOEError(
        "DOE_INVALID_INPUT",
        "alpha 必須是 rotatable、spherical、face 或不超過 10 的正數。",
        alpha=option,
    )


def _check_axial_settings(factors: list[ContinuousFactor], reach: float) -> list[str]:
    """Reject axial settings outside the stated limits; warn when they leave low/high."""
    warnings = []
    for factor in factors:
        low, high = factor.to_actual(-reach), factor.to_actual(reach)
        if (factor.limit_min is not None and low < factor.limit_min) or (
            factor.limit_max is not None and high > factor.limit_max
        ):
            raise DOEError(
                "DOE_INFEASIBLE_DESIGN",
                "軸點超出因子的可行限制；可改用 alpha=face 或 scaling=inscribed。",
                factor=factor.name,
                axial_low=low,
                axial_high=high,
                limit_min=factor.limit_min,
                limit_max=factor.limit_max,
            )
        if reach > 1:
            message = (
                f"{factor.name} 的軸點為 {low:g} 與 {high:g}，"
                f"超出 {factor.low:g} 至 {factor.high:g}，請確認材料與施工可行性。"
            )
            if low < 0 <= factor.low:
                message += "軸點下限為負值。"
            warnings.append(message)
    return warnings


def default_fraction(k: int) -> int:
    """The smallest factorial part of resolution V or higher."""
    return max((p for (n, p) in _GENERATORS if n == k), default=0)


class CentralCompositeEngine(DesignEngine):
    method_id = "D10"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        check_known(options, {"center_points", "alpha", "scaling", "fraction"})
        check_names(request.factors, minimum=2, maximum=8)
        factors = [parse_continuous(factor) for factor in request.factors]
        k = len(factors)
        center_points = get_int(options, "center_points", 5, 0)
        replicates = get_int(options, "replicates", 1, 1)
        fraction = get_int(options, "fraction", 0, 0)
        if fraction and (k, fraction) not in _GENERATORS:
            raise DOEError(
                "DOE_INVALID_INPUT",
                "此因子數沒有解析度 V 以上的對應部分因子設計。",
                factors=k,
                fraction=fraction,
            )
        # circumscribed: low/high are the factorial points and axial points may lie outside.
        # inscribed: the whole design is shrunk so that nothing lies outside low/high.
        scaling = get_choice(
            options, "scaling", "circumscribed", ("circumscribed", "inscribed")
        )
        factorial_runs = 2 ** (k - fraction)
        check_size(options, factorial_runs + 2 * k + center_points)
        alpha = _axial_distance(options.get("alpha", "rotatable"), k, factorial_runs)

        rows = [("factorial", row) for row in factorial_points(k, fraction)]
        for i in range(k):
            for sign in (-1, 1):
                rows.append(("axial", tuple(sign * alpha if j == i else 0 for j in range(k))))
        rows += [("center", (0,) * k)] * center_points

        shrink = max(alpha, 1.0) if scaling == "inscribed" else 1.0
        warnings = _check_axial_settings(factors, alpha / shrink)
        points = [
            Point(
                point_type,
                {f.name: float(x) for f, x in zip(factors, row, strict=True)},
                {f.name: f.to_actual(x / shrink) for f, x in zip(factors, row, strict=True)},
            )
            for point_type, row in rows
        ]
        diagnostics, model_warnings = quadratic_diagnostics(
            np.array([row for _, row in rows], dtype=float),
            replicates,
            replicates if options.get("blocking") else 1,
        )
        return assemble(
            self.method_id,
            request,
            points,
            {
                "center_points": center_points,
                "alpha": alpha,
                "scaling": scaling,
                "fraction": fraction,
                # Actual value change per coded unit; differs from low/high when inscribed.
                "coding": {
                    f.name: {"center": f.to_actual(0), "unit": f.half_range / shrink}
                    for f in factors
                },
                "diagnostics": diagnostics,
            },
            warnings + model_warnings,
        )
