"""D09 Box-Behnken design for 3 to 7 continuous factors.

Each block varies a few factors over a two-level factorial while the others stay
at the center. Blocks follow Box and Behnken (1960): all pairs for k = 3 to 5,
and balanced triples for k = 6 and 7.
"""

from itertools import combinations, product

import numpy as np

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.diagnostics import quadratic_diagnostics
from app.doe_engine.factors import check_names, parse_continuous
from app.doe_engine.options import check_known, check_size, get_int

_TRIPLES = {
    6: [(0, 1, 3), (1, 2, 4), (2, 3, 5), (0, 3, 4), (1, 4, 5), (0, 2, 5)],
    7: [(3, 4, 5), (0, 5, 6), (1, 4, 6), (0, 1, 3), (2, 3, 6), (0, 2, 4), (1, 2, 5)],
}


def edge_points(k: int) -> list[tuple[int, ...]]:
    """Non-center points in coded units."""
    points = []
    for block in _TRIPLES.get(k) or combinations(range(k), 2):
        for signs in product((-1, 1), repeat=len(block)):
            point = [0] * k
            for index, sign in zip(block, signs, strict=True):
                point[index] = sign
            points.append(tuple(point))
    return points


class BoxBehnkenEngine(DesignEngine):
    method_id = "D09"

    def generate(self, request: DesignRequest) -> DesignResult:
        check_known(request.options, {"center_points"})
        check_names(request.factors, minimum=3, maximum=7)
        factors = [parse_continuous(factor) for factor in request.factors]
        center_points = get_int(request.options, "center_points", 3, 0)
        replicates = get_int(request.options, "replicates", 1, 1)

        edges = edge_points(len(factors))
        check_size(request.options, len(edges) + center_points)
        rows = [("edge", row) for row in edges]
        rows += [("center", (0,) * len(factors))] * center_points

        points = [
            Point(
                point_type,
                {f.name: float(x) for f, x in zip(factors, row, strict=True)},
                {f.name: f.to_actual(x) for f, x in zip(factors, row, strict=True)},
            )
            for point_type, row in rows
        ]
        diagnostics, warnings = quadratic_diagnostics(
            np.array([row for _, row in rows], dtype=float),
            replicates,
            replicates if request.options.get("blocking") else 1,
        )
        return assemble(
            self.method_id,
            request,
            points,
            {"center_points": center_points, "diagnostics": diagnostics},
            warnings,
        )
