"""D05 polynomial regression designs, chosen by computer for a stated model.

The points come from a grid of candidate settings. Starting from several fixed random designs,
points are exchanged for candidates as long as that improves the criterion:
- D-optimal: the largest |X'X|, for precise coefficients;
- I-optimal: the smallest average prediction variance over the factor region.
The search does not depend on the run-order seed, so the same input gives the same points.

Limits on combinations of factors remove candidates, and add the points where the grid meets the
limits, so that the design can reach the corners of the region that is left.
"""

from itertools import product
from math import prod
from typing import Any

import numpy as np
from scipy.stats import qmc

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.constraints import Constraint, crossings, feasible, select
from app.doe_engine.diagnostics import model_diagnostics
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import ContinuousFactor, check_names
from app.doe_engine.model_matrix import model_matrix, parse_mixed
from app.doe_engine.options import check_known, check_size, get_choice, get_int
from app.doe_engine.rank import model_rank
from app.statistics.regression import DEGREES

MAX_CANDIDATES = 20_000
MAX_RUNS = 200
_GAIN = 1e-9  # smaller improvements are rounding noise


def _moments(
    names: list[str],
    levels: list[list[Any] | None],
    model: str,
    interactions: bool,
) -> np.ndarray:
    """Average of f(x) f(x)' over the region: uniform in each factor, equal for categories."""
    # Gauss-Legendre with degree + 1 nodes is exact for products of two model terms.
    nodes, weights = np.polynomial.legendre.leggauss(DEGREES[model] + 1)
    axes = [nodes.tolist() if choice is None else choice for choice in levels]
    shares = [
        (weights / 2).tolist() if choice is None else [1 / len(choice)] * len(choice)
        for choice in levels
    ]
    columns = list(zip(*product(*axes), strict=True))
    weight = np.array([prod(row) for row in product(*shares)])
    x = model_matrix(names, columns, [c is not None for c in levels], model, interactions)
    return x.T @ (x * weight[:, None])


Parsed = list[tuple[ContinuousFactor | None, list[Any] | None]]


def region_sample(
    constraints: list[Constraint], names: list[str], parsed: Parsed, size: int
) -> list[list[Any]]:
    """Evenly spread coded settings (labels for categories) that meet the constraints."""
    draws = qmc.Sobol(len(names), scramble=False).random(size)
    coded, actual = [], {}
    for name, (scale, levels), draw in zip(names, parsed, draws.T, strict=True):
        if levels is not None:
            values = [levels[int(u * len(levels))] for u in draw]
            actual[name] = values
            coded.append(values if scale is None else [scale.to_coded(v) for v in values])
        else:
            assert scale is not None
            codes = 2 * draw - 1
            actual[name] = scale.center + scale.half_range * codes
            coded.append(codes.tolist())
    inside = np.broadcast_to(
        feasible(constraints, {name: actual[name] for c in constraints for name in c.terms}),
        (size,),
    )
    return [[value for value, ok in zip(column, inside, strict=True) if ok] for column in coded]


def constrained_candidates(
    constraints: list[Constraint],
    names: list[str],
    parsed: Parsed,
    candidates: list[tuple],
    settings: list[tuple],
    axes: list[list[Any]],
) -> tuple[list[tuple], list[tuple]]:
    """The feasible candidates and the points where the grid meets the limits, sorted."""

    def keep(rows: list[tuple]) -> np.ndarray:
        columns = dict(zip(names, zip(*rows, strict=True), strict=True))
        return feasible(constraints, columns)

    found = {
        code: actual
        for code, actual, ok in zip(candidates, settings, keep(settings), strict=True)
        if ok
    }
    # Categories do not appear in constraints, so stand in their positions.
    free = [i for i, (_, levels) in enumerate(parsed) if levels is None]
    numeric = [
        list(range(len(axis))) if parsed[i][0] is None else axis for i, axis in enumerate(axes)
    ]
    points = crossings(constraints, names, free, numeric)
    if len(points) + len(found) > MAX_CANDIDATES:
        ends = [
            axis if parsed[i][0] is None else [axis[0], axis[-1]] for i, axis in enumerate(numeric)
        ]
        points = crossings(constraints, names, free, ends)
    low = np.array([axis[0] for axis in numeric])
    high = np.array([axis[-1] for axis in numeric])
    slack = 1e-9 * (high - low)
    points = points[((points >= low - slack) & (points <= high + slack)).all(axis=1)]
    extra: dict[tuple, tuple] = {}
    for row in np.clip(points, low, high).tolist():
        code, actual = [], []
        for value, (scale, levels), axis in zip(row, parsed, axes, strict=True):
            if scale is None:
                code.append(axis[int(value)])
                actual.append(axis[int(value)])
            elif levels is not None:
                code.append(scale.to_coded(value))
                actual.append(value)
            else:
                code.append(round(scale.to_coded(value), 9) + 0.0)
                actual.append(float(f"{value:.10g}"))
        extra.setdefault(tuple(code), tuple(actual))
    known = {tuple(c if isinstance(c, str) else round(c, 9) for c in code) for code in found}
    extra = {code: actual for code, actual in extra.items() if code not in known}
    if extra:
        inside = keep(list(extra.values()))
        found |= {
            code: actual for (code, actual), ok in zip(extra.items(), inside, strict=True) if ok
        }
    ordered = sorted(found, key=lambda code: [str(c) if isinstance(c, str) else c for c in code])
    return ordered, [found[code] for code in ordered]


def _start(x: np.ndarray, size: int, rng: np.random.RandomState) -> list[int]:
    """Some random points, then the candidates that add the most information."""
    p = x.shape[1]
    first = [int(i) for i in rng.randint(len(x), size=max(p // 2, 1))]
    while True:
        chosen = list(first)
        information = x[chosen].T @ x[chosen] + 1e-6 * np.eye(p)
        while len(chosen) < size:
            gain = np.einsum("ij,jk,ik->i", x, np.linalg.inv(information), x)
            best = int(np.argmax(np.round(gain / gain.max(), 9)))
            chosen.append(best)
            information += np.outer(x[best], x[best])
        if not first or model_rank(x[chosen]) == p:
            return chosen
        # The random points repeat each other; keep fewer of them.
        first.pop()


def _exchange(
    x: np.ndarray, chosen: list[int], moments: np.ndarray, criterion: str
) -> list[int]:
    """Replace points one at a time by the best candidate until nothing improves."""
    chosen = list(chosen)

    def prepare() -> tuple[np.ndarray, ...]:
        inverse = np.linalg.inv(x[chosen].T @ x[chosen])
        xa = x @ inverse
        d = np.einsum("ij,ij->i", xa, x)
        if criterion == "D":
            return xa, d
        spread = inverse @ moments @ inverse
        xq = x @ spread
        return xa, d, xq, np.einsum("ij,ij->i", xq, x), np.trace(inverse @ moments)

    state = prepare()
    for _ in range(100):
        improved = False
        for position, old in enumerate(chosen):
            xa, d = state[:2]
            cross = xa @ x[old]
            # Factor by which |X'X| grows when point `old` is replaced by each candidate.
            growth = (1 + d) * (1 - d[old]) + cross**2
            if criterion == "D":
                score = growth
            else:
                xq, q, trace = state[2:]
                saved = (1 - d[old]) * q + 2 * cross * (xq @ x[old]) - (1 + d) * q[old]
                with np.errstate(divide="ignore", invalid="ignore"):
                    score = np.where(growth > 1e-9, 1 + saved / growth / trace, 0)
            best = int(np.argmax(np.round(score, 10)))
            if score[best] > 1 + _GAIN:
                chosen[position] = best
                state = prepare()
                improved = True
        if not improved:
            break
    return chosen


def _merit(x: np.ndarray, chosen: list[int], moments: np.ndarray, criterion: str) -> float:
    """Larger is better."""
    information = x[chosen].T @ x[chosen]
    if criterion == "D":
        return float(np.linalg.slogdet(information)[1])
    return -float(np.trace(np.linalg.solve(information, moments)))


def _repeats(
    x: np.ndarray, chosen: list[int], count: int, moments: np.ndarray, criterion: str
) -> list[int]:
    """The design points most worth running again, each once before any twice."""
    added: list[int] = []
    left: list[int] = []
    for _ in range(count):
        left = left or sorted(set(chosen))
        merits = [_merit(x, [*chosen, *added, i], moments, criterion) for i in left]
        added.append(left.pop(int(np.argmax(np.round(merits, 9)))))
    return added


def optimal_points(
    x: np.ndarray, size: int, repeats: int, moments: np.ndarray, criterion: str
) -> tuple[list[int], int]:
    """Indices of the candidates to run, sorted, and the number of starting designs."""
    starts = int(np.clip(6e7 / (x.size * size), 2, 20))
    rng = np.random.RandomState(0)
    best: tuple[float, list[int]] | None = None
    for _ in range(starts):
        chosen = _exchange(x, _start(x, size - repeats, rng), moments, criterion)
        merit = _merit(x, chosen, moments, criterion)
        if best is None or merit > best[0] + _GAIN:
            best = merit, sorted(chosen)
    assert best is not None
    return sorted(best[1] + _repeats(x, best[1], repeats, moments, criterion)), starts


def optimality(
    x: np.ndarray, chosen: list[int], moments: np.ndarray, criterion: str,
    candidates: int, starts: int, repeats: int,
) -> dict[str, Any]:
    """How good the chosen rows of the candidate matrix are."""
    design = x[chosen]
    information = design.T @ design
    inverse = np.linalg.inv(information)
    return {
        "criterion": criterion,
        "candidates": candidates,
        "starts": starts,
        "repeats": repeats,
        # Relative to a (usually impossible) design with X'X = N·I.
        "d_efficiency": float(
            100 * np.exp(np.linalg.slogdet(information)[1] / x.shape[1]) / len(chosen)
        ),
        # Variance of a predicted mean, in units of one batch's error variance.
        "average_variance": float(np.trace(inverse @ moments)),
        "max_variance": float(np.einsum("ij,jk,ik->i", x, inverse, x).max()),
    }


class PolynomialRegressionEngine(DesignEngine):
    method_id = "D05"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        check_known(
            options,
            {"model", "interactions", "criterion", "runs", "repeats", "candidate_levels"},
        )
        check_names(request.factors, minimum=1, maximum=8)
        model = get_choice(options, "model", "quadratic", tuple(DEGREES))
        interactions = get_choice(options, "interactions", True, (True, False))
        criterion = get_choice(options, "criterion", "D", ("D", "I"))
        replicates = get_int(options, "replicates", 1, 1)
        names = [factor["name"] for factor in request.factors]
        parsed = [parse_mixed(factor) for factor in request.factors]
        grid = get_int(options, "candidate_levels", 5 if model == "cubic" else 3, 2)

        # Candidate settings: actual values, and codes for continuous factors.
        actual_levels, model_levels = [], []
        for scale, levels in parsed:
            if scale is None:
                actual_levels.append(levels)
                model_levels.append(levels)
                continue
            codes = (
                np.linspace(-1, 1, grid).round(12).tolist()
                if levels is None
                else [scale.to_coded(level) for level in levels]
            )
            actual_levels.append([scale.to_actual(c) for c in codes] if levels is None else levels)
            model_levels.append(codes)
        count = prod(map(len, model_levels))
        if count > MAX_CANDIDATES:
            raise DOEError(
                "DOE_INFEASIBLE_DESIGN", "候選組合過多，請減少因子或 candidate_levels。",
                candidates=count, limit=MAX_CANDIDATES,
            )
        categorical = [scale is None for scale, _ in parsed]
        candidates, settings = list(product(*model_levels)), list(product(*actual_levels))
        constraints, _ = select(request.constraints, names)
        if constraints:
            candidates, settings = constrained_candidates(
                constraints, names, parsed, candidates, settings, actual_levels
            )
            if not candidates:
                raise DOEError(
                    "DOE_INFEASIBLE_DESIGN", "高低水準內沒有任何組合同時符合所有限制。"
                )
            count = len(candidates)
            if count > MAX_CANDIDATES:
                raise DOEError(
                    "DOE_INFEASIBLE_DESIGN", "候選組合過多，請減少因子或 candidate_levels。",
                    candidates=count, limit=MAX_CANDIDATES,
                )
        x = model_matrix(
            names, list(zip(*candidates, strict=True)), categorical, model, interactions
        )
        terms = x.shape[1]
        if model_rank(x) < terms:
            raise DOEError(
                "DOE_RANK_DEFICIENT",
                "符合限制的組合不足以估計指定的模型；請放寬限制、擴大水準範圍或改用較簡單的模型。"
                if constraints
                else "因子的水準數不足以估計指定的模型：二次項至少要三個水準，三次項至少四個。",
                model=model,
            )
        repeats = get_int(options, "repeats", 3, 0)
        runs = get_int(options, "runs", terms + 3 + repeats, 1)
        if runs - repeats < terms or runs > MAX_RUNS:
            raise DOEError(
                "DOE_INFEASIBLE_DESIGN",
                f"此模型有 {terms} 項，扣除重複點後至少需要 {terms} 次試驗，"
                f"總次數上限為 {MAX_RUNS}。",
                runs=runs, repeats=repeats, model_terms=terms,
            )
        check_size(options, runs)

        moments = _moments(
            names,
            [levels if scale is None else None for scale, levels in parsed],
            model,
            interactions,
        )
        if constraints:
            # Average over the region that is left instead of the whole box.
            sample = region_sample(constraints, names, parsed, 2**13)
            rows = (
                model_matrix(names, sample, categorical, model, interactions)
                if len(sample[0]) >= 200
                else x
            )
            moments = rows.T @ rows / len(rows)
        chosen, starts = optimal_points(x, runs, repeats, moments, criterion)
        points = [
            Point(
                "optimal",
                {
                    name: value
                    for name, value, kind in zip(names, candidates[i], categorical, strict=True)
                    if not kind
                },
                dict(zip(names, settings[i], strict=True)),
            )
            for i in chosen
        ]
        diagnostics, warnings = model_diagnostics(
            x[chosen], np.array(chosen, dtype=float).reshape(-1, 1), replicates,
            replicates if options.get("blocking") else 1,
            model=model, advice="請增加試驗次數或減少模型項。",
        )
        return assemble(
            self.method_id,
            request,
            points,
            {
                "suggested_model": {"type": model, "include_interactions": interactions},
                "optimality": optimality(
                    x, chosen, moments, criterion, count, starts, repeats
                ),
                "diagnostics": diagnostics,
            },
            [
                "試驗點依指定的模型選出；若實際關係比模型複雜，預測可能有偏差，請看失適性檢定。",
                *warnings,
            ],
        )
