"""D05 polynomial regression designs, chosen by computer for a stated model.

The points come from a grid of candidate settings. Starting from several fixed random designs,
points are exchanged for candidates as long as that improves the criterion:
- D-optimal: the largest |X'X|, for precise coefficients;
- I-optimal: the smallest average prediction variance over the factor region.
The search does not depend on the run-order seed, so the same input gives the same points.
"""

from itertools import product
from math import prod
from typing import Any

import numpy as np

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.diagnostics import model_diagnostics
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import check_names
from app.doe_engine.model_matrix import model_matrix, parse_mixed
from app.doe_engine.options import check_known, check_size, get_choice, get_int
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
        if not first or np.linalg.matrix_rank(x[chosen]) == p:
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
        candidates = list(product(*model_levels))
        x = model_matrix(
            names, list(zip(*candidates, strict=True)), categorical, model, interactions
        )
        terms = x.shape[1]
        if np.linalg.matrix_rank(x) < terms:
            raise DOEError(
                "DOE_RANK_DEFICIENT",
                "因子的水準數不足以估計指定的模型：二次項至少要三個水準，三次項至少四個。",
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
        chosen, starts = optimal_points(x, runs, repeats, moments, criterion)
        settings = list(product(*actual_levels))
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
        design = x[chosen]
        diagnostics, warnings = model_diagnostics(
            design, np.array(chosen, dtype=float).reshape(-1, 1), replicates,
            replicates if options.get("blocking") else 1,
            model=model, advice="請增加試驗次數或減少模型項。",
        )
        inverse = np.linalg.inv(design.T @ design)
        variance = np.einsum("ij,jk,ik->i", x, inverse, x)
        return assemble(
            self.method_id,
            request,
            points,
            {
                "suggested_model": {"type": model, "include_interactions": interactions},
                "optimality": {
                    "criterion": criterion,
                    "candidates": count,
                    "starts": starts,
                    "repeats": repeats,
                    # Relative to a (usually impossible) design with X'X = N·I.
                    "d_efficiency": float(
                        100 * np.exp(np.linalg.slogdet(design.T @ design)[1] / terms) / runs
                    ),
                    # Variance of a predicted mean, in units of one batch's error variance.
                    "average_variance": float(np.trace(inverse @ moments)),
                    "max_variance": float(variance.max()),
                },
                "diagnostics": diagnostics,
            },
            [
                "試驗點依指定的模型選出；若實際關係比模型複雜，預測可能有偏差，請看失適性檢定。",
                *warnings,
            ],
        )
