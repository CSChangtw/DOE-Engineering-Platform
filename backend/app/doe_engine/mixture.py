"""D06 mixture designs: simplex-lattice, simplex-centroid and extreme vertices.

With other factors besides the components, see combined.py.

The components always sum to a fixed total, so they cannot be varied independently and the
factorial engines do not apply. Coded values are L-pseudocomponents: with lower bounds L and
R = total - sum(L), component i is L_i + R × coded_i, and the coded values sum to one.
"""

from dataclasses import dataclass
from itertools import combinations, combinations_with_replacement, product
from typing import Any

import numpy as np

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.constraints import Constraint, polytope_vertices, select
from app.doe_engine.diagnostics import model_diagnostics
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import check_names, is_number
from app.doe_engine.options import check_known, check_size, get_choice, get_int
from app.doe_engine.scheffe import SCHEFFE_MODELS, scheffe_matrix

KINDS = ("simplex_lattice", "simplex_centroid", "extreme_vertices")
_TOLERANCE = 1e-9  # relative to the total


@dataclass(frozen=True)
class Component:
    name: str
    low: float
    high: float


def parse_component(factor: dict[str, Any], total: float | None = None) -> Component:
    """Without a total, only what is wrong for any total is rejected."""
    name = factor["name"]
    if factor.get("type", "continuous") != "mixture":
        raise DOEError(
            "DOE_INVALID_INPUT",
            "此配方設計只能使用配方成分；要加入其他因子，請用配方與製程合併設計（combined）。",
            factor=name,
        )
    extra = sorted({"levels", "limit_min", "limit_max"} & set(factor))
    if extra:
        raise DOEError(
            "DOE_INVALID_INPUT", "配方成分只設定下限與上限。", factor=name, fields=extra
        )
    low, high = factor.get("low"), factor.get("high")
    if not is_number(low) or not is_number(high) or not 0 <= low < high:
        raise DOEError(
            "DOE_INVALID_FACTOR_RANGE", "成分下限不可為負值，且必須小於上限。",
            factor=name, low=low, high=high,
        )
    if total is not None and high > total * (1 + _TOLERANCE):
        raise DOEError(
            "DOE_INVALID_FACTOR_RANGE", "成分上限不可大於配方總量。",
            factor=name, high=high, total=total,
        )
    return Component(name, float(low), float(high))


def _lattice(q: int, degree: int) -> np.ndarray:
    rows = []
    for chosen in combinations_with_replacement(range(q), degree):
        rows.append([chosen.count(i) / degree for i in range(q)])
    return np.array(rows)


def _centroids(q: int) -> np.ndarray:
    rows = []
    for size in range(1, q + 1):
        for chosen in combinations(range(q), size):
            rows.append([1 / size if i in chosen else 0.0 for i in range(q)])
    return np.array(rows)


def extreme_vertices(low: np.ndarray, high: np.ndarray, total: float) -> np.ndarray:
    """Corners of the region: all components but one at a bound (McLean and Anderson, 1966)."""
    q, slack = len(low), _TOLERANCE * total
    found: dict[tuple[float, ...], np.ndarray] = {}
    for free in range(q):
        others = [i for i in range(q) if i != free]
        for choice in product((0, 1), repeat=q - 1):
            point = np.zeros(q)
            point[others] = np.where(np.array(choice) == 1, high[others], low[others])
            rest = total - point.sum()
            if low[free] - slack <= rest <= high[free] + slack:
                point[free] = min(max(rest, low[free]), high[free])
                found.setdefault(tuple(np.round(point / total, 9) + 0.0), point)
    return np.array([found[key] for key in sorted(found, reverse=True)])


def edge_midpoints(
    vertices: np.ndarray, low: np.ndarray, high: np.ndarray, total: float
) -> np.ndarray:
    """Vertices are joined by an edge when they share all but two component bounds."""
    slack = _TOLERANCE * total
    at_bound = np.hstack([abs(vertices - low) <= slack, abs(vertices - high) <= slack])
    shared = at_bound.astype(int) @ at_bound.T.astype(int)
    pairs = [
        (i, j)
        for i, j in combinations(range(len(vertices)), 2)
        if shared[i, j] >= vertices.shape[1] - 2
    ]
    return np.array([(vertices[i] + vertices[j]) / 2 for i, j in pairs])


def constrained_region(
    names: list[str], low: np.ndarray, high: np.ndarray, total: float,
    constraints: list[Constraint],
) -> tuple[np.ndarray, np.ndarray]:
    """Corners and edge midpoints of the region left by the bounds and the constraints."""
    q = len(names)
    rows = [*np.eye(q), *-np.eye(q)]
    limits = [*high / total, *-low / total]
    for constraint in constraints:
        for terms, bound in constraint.sides():
            rows.append(np.array([terms.get(name, 0.0) for name in names]))
            limits.append(bound / total)
    # The last component is one minus the others.
    matrix, bounds = np.array(rows), np.array(limits)
    reduced, room = matrix[:, :-1] - matrix[:, -1:], bounds - matrix[:, -1]
    corners = polytope_vertices(reduced, room)
    if corners is None:
        raise DOEError(
            "DOE_INFEASIBLE_DESIGN",
            "符合限制的配方太少，沒有可調整的空間；請放寬成分範圍或限制："
            f"「{'」「'.join(c.label for c in constraints)}」。",
        )
    lengths = np.linalg.norm(reduced, axis=1)
    active = np.abs(corners @ reduced.T - room) <= 1e-7 * np.maximum(lengths, 1)
    active &= lengths > 1e-12
    vertices = np.column_stack([corners, 1 - corners.sum(axis=1)]).round(10) + 0.0
    order = np.lexsort(-vertices.T[::-1])
    vertices, active = vertices[order], active[order]
    edges = [
        (vertices[i] + vertices[j]) / 2
        for i, j in combinations(range(len(vertices)), 2)
        # An edge lies in all but one dimension's worth of independent limits.
        if (shared := active[i] & active[j]).sum() >= q - 2
        and np.linalg.matrix_rank(reduced[shared], tol=1e-9) == q - 2
    ]
    return vertices * total, np.array(edges).reshape(-1, q) * total


def rounded(value: float) -> float:
    return float(f"{value:.12g}") + 0.0


def check_region(
    names: list[str], low: np.ndarray, high: np.ndarray, total: float
) -> list[str]:
    """Reject bounds that leave no room to vary; report bounds that cannot be reached."""
    slack = _TOLERANCE * total
    if low.sum() >= total - slack or high.sum() <= total + slack:
        raise DOEError(
            "DOE_INFEASIBLE_DESIGN",
            f"成分下限合計 {low.sum():g}、上限合計 {high.sum():g}，"
            f"必須分別小於與大於配方總量 {total:g}，才有可調整的配方。",
            sum_low=rounded(low.sum()), sum_high=rounded(high.sum()), total=total,
        )
    warnings = []
    for name, a, b in zip(names, low, high, strict=True):
        least, most = total - (high.sum() - b), total - (low.sum() - a)
        if least > a + slack:
            warnings.append(f"{name} 受其他成分上限影響，實際最低為 {least:g}，不是 {a:g}。")
        if most < b - slack:
            warnings.append(f"{name} 受其他成分下限影響，實際最高為 {most:g}，不是 {b:g}。")
    return warnings


class MixtureEngine(DesignEngine):
    method_id = "D06"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        process = [f for f in request.factors if f.get("type") != "mixture"]
        if options.get("design") == "combined" or (process and "design" not in options):
            from app.doe_engine.combined import generate_combined

            return generate_combined(request)
        check_known(
            options,
            {"design", "degree", "total", "model", "center_points", "axial_points",
             "edge_points"},
        )
        check_names(request.factors, minimum=3, maximum=8)
        total = options.get("total", 1)
        if not is_number(total) or total <= 0:
            raise DOEError("DOE_INVALID_INPUT", "配方總量必須是正數。", total=total)
        components = [parse_component(factor, total) for factor in request.factors]
        kind = get_choice(options, "design", KINDS[0], KINDS)
        model = get_choice(options, "model", "quadratic", tuple(SCHEFFE_MODELS))
        center_points = get_int(options, "center_points", 3, 0)
        axial = get_choice(options, "axial_points", False, (True, False))
        for name, owner in (("degree", KINDS[0]), ("edge_points", KINDS[2])):
            if name in options and kind != owner:
                raise DOEError("DOE_INVALID_INPUT", "此選項不適用於所選的配方設計。", option=name)

        names = [component.name for component in components]
        low = np.array([component.low for component in components])
        high = np.array([component.high for component in components])
        warnings = check_region(names, low, high, total)
        spread = total - low.sum()
        q = len(names)
        # Without upper bounds that cut it off, the region is itself a simplex.
        simplex = bool((high >= low + spread - _TOLERANCE * total).all())

        if kind == "extreme_vertices":
            constraints, _ = select(request.constraints, names)
            if constraints:
                vertices, edges = constrained_region(names, low, high, total, constraints)
            else:
                vertices = extreme_vertices(low, high, total)
                edges = edge_midpoints(vertices, low, high, total)
            groups = [("vertex", vertices)]
            if get_choice(options, "edge_points", True, (True, False)):
                groups.append(("edge", edges))
        else:
            if not simplex:
                raise DOEError(
                    "DOE_INFEASIBLE_DESIGN",
                    "成分上限使可行範圍不是完整的單體，此設計的部分配方會超出上限；"
                    "請改用極端頂點設計。",
                    reachable_high=dict(
                        zip(names, map(rounded, low + spread), strict=True)
                    ),
                )
            degree = get_int(options, "degree", 2, 1)
            if degree > 4:
                raise DOEError("DOE_INVALID_INPUT", "格子階數最多為 4。", degree=degree)
            coded = _lattice(q, degree) if kind == "simplex_lattice" else _centroids(q)
            corner = coded.max(axis=1) == 1
            vertices = low + spread * coded[corner]
            groups = [("vertex", vertices)]
            if not corner.all():
                groups.append(("blend", low + spread * coded[~corner]))
        centroid = vertices.mean(axis=0)
        if axial:
            groups.append(("axial", (vertices + centroid) / 2))
        if center_points:
            groups.append(("center", np.tile(centroid, (center_points, 1))))
        rows = np.vstack([group for _, group in groups])
        types = [name for name, group in groups for _ in group]
        check_size(options, len(rows))

        coded = (rows - low) / spread
        replicates = get_int(options, "replicates", 1, 1)
        diagnostics, model_warnings = model_diagnostics(
            scheffe_matrix(coded, model),
            coded,
            replicates,
            replicates if options.get("blocking") else 1,
            model=f"scheffe_{model}",
            advice="請提高格子階數、加入其他配方點，或改用較簡單的模型。",
        )
        points = [
            Point(
                point_type,
                {name: rounded(x) for name, x in zip(names, z, strict=True)},
                {name: rounded(x) for name, x in zip(names, row, strict=True)},
            )
            for point_type, row, z in zip(types, rows, coded, strict=True)
        ]
        return assemble(
            self.method_id,
            request,
            points,
            {
                "design": kind,
                "model": model,
                "center_points": center_points,
                "mixture": {"total": float(total)},
                "coding": {
                    c.name: {"center": c.low, "unit": rounded(spread)} for c in components
                },
                "diagnostics": diagnostics,
            },
            warnings + model_warnings,
        )
