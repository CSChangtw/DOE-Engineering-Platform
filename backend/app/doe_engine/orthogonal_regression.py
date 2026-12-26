"""D04 orthogonal designs for first- and second-order regression.

First order: a two-level factorial (or fraction) with center points.
Second order: a central composite design whose axial distance makes every pair of model
columns orthogonal once the squared terms are measured from their averages.
"""

from itertools import combinations
from math import sqrt
from typing import Any

import numpy as np

from app.doe_engine import central_composite
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.central_composite import CentralCompositeEngine
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import check_names, parse_continuous
from app.doe_engine.fractional_factorial import default_fraction, two_level_design
from app.doe_engine.options import COMMON_OPTIONS, check_known, check_size, get_choice, get_int

_ZERO = 1e-9


def orthogonal_alpha(factorial_runs: int, total_runs: int) -> float:
    """Axial distance at which the centered squares of a central composite are orthogonal."""
    return sqrt((sqrt(factorial_runs * total_runs) - factorial_runs) / 2)


def orthogonality(
    names: list[str], runs: list[dict[str, Any]], order: int, interactions: bool
) -> dict[str, Any]:
    """The information matrix of the model, with squares measured from their averages."""
    coded = np.array([[run["coded"][name] for name in names] for run in runs])
    labels, columns = ["截距"], [np.ones(len(coded))]
    for i, name in enumerate(names):
        labels.append(name)
        columns.append(coded[:, i])
    if interactions:
        for i, j in combinations(range(len(names)), 2):
            labels.append(f"{names[i]}×{names[j]}")
            columns.append(coded[:, i] * coded[:, j])
    if order == 2:
        for i, name in enumerate(names):
            square = coded[:, i] ** 2
            labels.append(f"{name}²（扣除平均）")
            columns.append(square - square.mean())
    x = np.column_stack(columns)
    xtx = x.T @ x
    size = np.sqrt(np.diag(xtx))
    scaled = xtx / np.outer(size, size)
    largest = float(np.abs(scaled - np.eye(len(labels))).max())
    return {
        "terms": labels,
        "xtx": [[float(f"{v:.10g}") if abs(v) > _ZERO else 0.0 for v in row] for row in xtx],
        # Cosine between two model columns: 0 means orthogonal, 1 means inseparable.
        "max_off_diagonal": largest if largest > _ZERO else 0.0,
        "orthogonal": largest <= _ZERO,
        "rank": int(np.linalg.matrix_rank(x)),
        "condition_number": float(np.linalg.cond(x / size)),
    }


class OrthogonalRegressionEngine(DesignEngine):
    method_id = "D04"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        check_known(options, {"order", "center_points", "fraction", "scaling"})
        order = get_choice(options, "order", 2, (1, 2))
        check_names(request.factors, minimum=2, maximum=8)
        for factor in request.factors:
            parse_continuous(factor)
        k = len(request.factors)
        names = [factor["name"] for factor in request.factors]
        center_points = get_int(options, "center_points", 3, 0)
        if order == 1:
            if "scaling" in options:
                raise DOEError("DOE_INVALID_INPUT", "一次迴歸正交設計沒有軸點，不使用 scaling。")
            fraction = get_int(options, "fraction", 0 if k <= 3 else default_fraction(k), 0)
            result = two_level_design(self.method_id, request, fraction, center_points)
            interactions = result.metadata.get("resolution", 5) >= 5
            model = {"type": "linear", "include_interactions": interactions}
        else:
            fraction = get_int(options, "fraction", central_composite.default_fraction(k), 0)
            factorial_runs = 2 ** max(k - fraction, 0)
            size = factorial_runs + 2 * k + center_points
            check_size(options, size)
            common = {key: options[key] for key in COMMON_OPTIONS & options.keys()}
            result = CentralCompositeEngine().generate(
                DesignRequest(
                    request.factors,
                    common
                    | {
                        "center_points": center_points,
                        "fraction": fraction,
                        "alpha": orthogonal_alpha(factorial_runs, size),
                        # By convention low and high are the outermost settings here.
                        "scaling": options.get("scaling", "inscribed"),
                    },
                    request.random_seed,
                )
            )
            result.method_id = self.method_id
            interactions = True
            model = {"type": "quadratic", "include_interactions": True}
        result.metadata |= {
            "order": order,
            "suggested_model": model,
            "orthogonality": orthogonality(names, result.runs, order, interactions),
        }
        return result
