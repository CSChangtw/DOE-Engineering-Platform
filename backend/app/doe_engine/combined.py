"""D06 for mixtures made under varying process settings, chosen by computer.

Components (for example binder proportions) are combined with other factors such as the
water-binder ratio or the curing. Crossing a whole mixture design with a whole factorial takes
many runs, so the points are selected for a stated model instead, as in D05:

    Scheffé terms of the components + process main effects, interactions and squares
    + every component × every process factor.

This is the model of Kowalski, Cornell and Vining (2000) for the quadratic case. Candidates are
the corners, edge midpoints, centroid and inner points of the mixture region, each with every
combination of process levels.
"""

from itertools import combinations, product
from math import prod
from typing import Any

import numpy as np

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignRequest, DesignResult
from app.doe_engine.constraints import feasible, select
from app.doe_engine.diagnostics import model_diagnostics
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import check_names, is_number
from app.doe_engine.mixture import (
    check_region,
    constrained_region,
    edge_midpoints,
    extreme_vertices,
    parse_component,
    rounded,
)
from app.doe_engine.model_matrix import parse_mixed
from app.doe_engine.optimal import (
    MAX_CANDIDATES,
    MAX_RUNS,
    Parsed,
    constrained_candidates,
    optimal_points,
    optimality,
    region_sample,
)
from app.doe_engine.options import check_known, check_size, get_choice, get_int
from app.doe_engine.rank import model_rank
from app.doe_engine.scheffe import SCHEFFE_MODELS, scheffe_terms
from app.statistics.regression import FactorData, combined_terms

LEVELS = 3
_SAMPLE = 2**12


def split_factors(
    factors: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Components and process factors."""
    components = [f for f in factors if f.get("type") == "mixture"]
    return components, [f for f in factors if f.get("type") != "mixture"]


def model_columns(
    names: list[str],
    blends: np.ndarray,
    process: list[str],
    settings: list[list[Any]],
    categorical: list[bool],
    model: str,
    interactions: bool,
) -> np.ndarray:
    """The regression model of the analysis, for coded settings that are still being planned."""
    factors = [FactorData(n, column, component=True) for n, column in zip(names, blends.T, strict=True)]
    factors += [
        FactorData(n, column, kind)
        for n, column, kind in zip(process, settings, categorical, strict=True)
    ]
    return np.column_stack([t.columns for t in combined_terms(factors, model, interactions)])


def model_terms(factors: list[dict[str, Any]], model: str, interactions: bool) -> int:
    """Number of columns of the model."""
    components, process = split_factors(factors)
    parsed = [parse_mixed(factor) for factor in process]
    widths = [1 if scale is not None else len(levels or []) - 1 for scale, levels in parsed]
    count = len(scheffe_terms(len(components), model)) + sum(widths)
    if interactions:
        count += (len(components) - 1) * sum(widths)
        count += sum(a * b for a, b in combinations(widths, 2))
    if model != "linear":
        count += sum(scale is not None for scale, _ in parsed)
    return count


def _blend_sample(
    low: np.ndarray, high: np.ndarray, total: float, names: list[str], constraints: list
) -> np.ndarray:
    """Pseudocomponents spread uniformly over the mixture region; few if it is very narrow."""
    spread = total - low.sum()
    draws = np.random.RandomState(0).dirichlet(np.ones(len(low)), 2**15)
    actual = low + spread * draws
    inside = (actual <= high).all(axis=1) & feasible(
        constraints, dict(zip(names, actual.T, strict=True))
    )
    return draws[inside][:_SAMPLE]


def generate_combined(request: DesignRequest) -> DesignResult:
    options = request.options
    check_known(
        options,
        {"design", "total", "model", "interactions", "criterion", "runs", "repeats"},
    )
    check_names(request.factors, minimum=1, maximum=8)
    components, process = split_factors(request.factors)
    if len(components) < 3 or not process:
        raise DOEError(
            "DOE_INVALID_INPUT",
            "配方與製程合併設計需要至少三個配方成分和一個其他因子；"
            "只有兩個成分時，請改用取代率等連續因子。",
            components=len(components), process_factors=len(process),
        )
    total = options.get("total", 1)
    if not is_number(total) or total <= 0:
        raise DOEError("DOE_INVALID_INPUT", "配方總量必須是正數。", total=total)
    model = get_choice(options, "model", "quadratic", tuple(SCHEFFE_MODELS))
    interactions = get_choice(options, "interactions", True, (True, False))
    criterion = get_choice(options, "criterion", "D", ("D", "I"))
    replicates = get_int(options, "replicates", 1, 1)

    # Mixture part, in actual amounts.
    parts = [parse_component(factor, total) for factor in components]
    names = [part.name for part in parts]
    low, high = np.array([p.low for p in parts]), np.array([p.high for p in parts])
    warnings = check_region(names, low, high, total)
    spread = total - low.sum()
    limits, _ = select(request.constraints, names)
    if limits:
        vertices, edges = constrained_region(names, low, high, total, limits)
    else:
        vertices = extreme_vertices(low, high, total)
        edges = edge_midpoints(vertices, low, high, total)
    centroid = vertices.mean(axis=0)
    groups = [vertices, centroid[None], edges, (vertices + centroid) / 2]

    # Process part: a grid of settings.
    labels = [factor["name"] for factor in process]
    parsed: Parsed = [parse_mixed(factor) for factor in process]
    codes, actuals = [], []
    for scale, levels in parsed:
        if scale is None:
            codes.append(levels)
            actuals.append(levels)
        elif levels is None:
            grid = np.linspace(-1, 1, LEVELS).tolist()
            codes.append(grid)
            actuals.append([scale.to_actual(c) for c in grid])
        else:
            codes.append([scale.to_coded(level) for level in levels])
            actuals.append(levels)
    if prod(map(len, codes)) > MAX_CANDIDATES:
        raise DOEError("DOE_INFEASIBLE_DESIGN", "候選組合過多，請減少因子或水準。")
    coded_settings, settings = list(product(*codes)), list(product(*actuals))
    process_limits, _ = select(request.constraints, labels)
    if process_limits:
        coded_settings, settings = constrained_candidates(
            process_limits, labels, parsed, coded_settings, settings, actuals
        )
        if not settings:
            raise DOEError("DOE_INFEASIBLE_DESIGN", "高低水準內沒有任何組合同時符合所有限制。")
    # The inner points matter least, so they go first when there are too many candidates.
    while len(groups) > 2 and sum(map(len, groups)) * len(settings) > MAX_CANDIDATES:
        groups.pop()
    blends = np.vstack([group for group in groups if len(group)])
    count = len(blends) * len(settings)
    if count > MAX_CANDIDATES:
        raise DOEError(
            "DOE_INFEASIBLE_DESIGN", "候選組合過多，請減少因子或水準。",
            candidates=count, limit=MAX_CANDIDATES,
        )

    categorical = [scale is None for scale, _ in parsed]
    pseudo = (blends - low) / spread
    pairs = [(i, j) for i in range(len(blends)) for j in range(len(settings))]

    def columns(points: np.ndarray, columns_of_process: list[list[Any]]) -> np.ndarray:
        return model_columns(
            names, points, labels, columns_of_process, categorical, model, interactions
        )

    x = columns(
        pseudo[[i for i, _ in pairs]],
        [[coded_settings[j][k] for _, j in pairs] for k in range(len(labels))],
    )
    terms = x.shape[1]
    if model_rank(x) < terms:
        raise DOEError(
            "DOE_RANK_DEFICIENT",
            "可行的配方或因子水準不足以估計指定的模型；"
            "請放寬範圍或限制，連續因子至少給三個水準，或改用較簡單的模型。",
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

    # Average over the region, for the I criterion and the reported variance.
    mixes = _blend_sample(low, high, total, names, limits)
    process_sample = region_sample(process_limits, labels, parsed, _SAMPLE)
    size = len(process_sample[0])
    sample = x
    if len(mixes) >= 200 and size >= 200:
        sample = columns(mixes[np.arange(size) % len(mixes)], process_sample)
    moments = sample.T @ sample / len(sample)

    chosen, starts = optimal_points(x, runs, repeats, moments, criterion)
    points = []
    for index in chosen:
        i, j = pairs[index]
        code = dict(zip(names, map(rounded, pseudo[i]), strict=True))
        code |= {
            name: value
            for name, value, kind in zip(labels, coded_settings[j], categorical, strict=True)
            if not kind
        }
        actual = dict(zip(names, map(rounded, blends[i]), strict=True))
        actual |= dict(zip(labels, settings[j], strict=True))
        # Keep the order in which the factors were given.
        order = [factor["name"] for factor in request.factors]
        points.append(
            Point(
                "optimal",
                {name: code[name] for name in order if name in code},
                {name: actual[name] for name in order},
            )
        )
    diagnostics, model_warnings = model_diagnostics(
        x[chosen], np.array(chosen, dtype=float).reshape(-1, 1), replicates,
        replicates if options.get("blocking") else 1,
        model=f"scheffe_{model}", advice="請增加試驗次數或減少模型項。",
    )
    return assemble(
        "D06",
        request,
        points,
        {
            "design": "combined",
            "model": model,
            "mixture": {"total": float(total), "components": names},
            "suggested_model": {"type": model, "include_interactions": interactions},
            "optimality": optimality(x, chosen, moments, criterion, count, starts, repeats),
            "diagnostics": diagnostics,
        },
        [
            *warnings,
            "試驗點依指定的模型選出；若實際關係比模型複雜，預測可能有偏差，請看失適性檢定。",
            *model_warnings,
        ],
    )
