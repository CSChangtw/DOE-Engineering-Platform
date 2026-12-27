"""D07 uniform designs: few runs spread evenly over the factor region.

U tables follow the good lattice point construction (Fang, 1980): row i of the column with
generator h is i·h mod n, for h coprime to n. U* tables are those of n + 1 without the last row.
Columns are chosen for the smallest centered L2 discrepancy (Hickernell, 1998). Designs whose
factors have their own number of levels are found by a search instead, and labelled as such.

When limits on combinations of factors rule out some of those points, the design is instead the
set of feasible points closest to the region that is left, by energy distance (Szekely and Rizzo).
"""

from itertools import combinations
from math import gcd, lcm, sqrt
from typing import Any

import numpy as np
from scipy.stats import qmc

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.constraints import Constraint, feasible, select
from app.doe_engine.diagnostics import model_diagnostics
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import check_names
from app.doe_engine.model_matrix import largest_correlation, model_matrix, parse_mixed
from app.doe_engine.optimal import Parsed, region_sample
from app.doe_engine.options import check_known, check_size, get_choice, get_int
from app.doe_engine.rank import model_rank

MAX_RUNS = 100
_MAX_CHOICES = 3000
_STEPS = 3000

Table = tuple[np.ndarray, tuple[int, ...] | None]


def discrepancy(table: np.ndarray, levels: list[int], method: str = "CD") -> float:
    """Discrepancy of levels 1..q placed at (2u - 1) / 2q. SciPy returns its square."""
    return sqrt(max(qmc.discrepancy((2 * table - 1) / (2 * np.array(levels)), method=method), 0))


def lattice(runs: int, generators: tuple[int, ...], star: bool) -> np.ndarray:
    modulus = runs + 1 if star else runs
    table = np.arange(1, runs + 1)[:, None] * np.array(generators) % modulus
    return np.where(table == 0, modulus, table)


def u_table(runs: int, factors: int, star: bool) -> Table | None:
    """The best columns of the U or U* table with this many runs, if it has enough."""
    modulus = runs + 1 if star else runs
    usable = [h for h in range(1, modulus) if gcd(h, modulus) == 1]
    if len(usable) < factors:
        return None
    # Multiplying all generators by a constant only reorders the runs, so 1 can be fixed.
    choices = []
    for rest in combinations(usable[1:], factors - 1):
        choices.append((1, *rest))
        if len(choices) > _MAX_CHOICES:
            # Too many to try: use powers of one generator (Korobov), the usual shortcut.
            powers = (tuple(pow(a, j, modulus) for j in range(factors)) for a in usable[1:])
            choices = [row for row in powers if len(set(row)) == factors]
            break
    best: tuple[float, Table] | None = None
    for generators in choices:
        table = lattice(runs, generators, star)
        value = discrepancy(table, [runs] * factors)
        if (best is None or value < best[0] - 1e-12) and largest_correlation(table) < 0.999:
            best = value, (table, generators)
    return best and best[1]


def optimized_table(runs: int, levels: list[int]) -> np.ndarray:
    """Every level equally often, with swaps within columns to lower the discrepancy."""
    rng = np.random.RandomState(0)
    columns = [np.repeat(np.arange(1, q + 1), runs // q) for q in levels]
    best: tuple[float, np.ndarray] | None = None
    for _ in range(3):
        table = np.column_stack([rng.permutation(column) for column in columns])
        value = discrepancy(table, levels)
        for step in range(_STEPS):
            column = rng.randint(len(levels))
            a, b = rng.randint(runs, size=2)
            if table[a, column] == table[b, column]:
                continue
            table[[a, b], column] = table[[b, a], column]
            new = discrepancy(table, levels)
            # Accept slightly worse tables early on, to leave poor local optima.
            if new <= value * (1 + 0.02 * (1 - step / _STEPS) ** 2):
                value = new
                if best is None or value < best[0] - 1e-12:
                    best = value, table.copy()
            else:
                table[[a, b], column] = table[[b, a], column]
    assert best is not None
    return best[1][np.lexsort(best[1].T[::-1])]


def random_discrepancy(runs: int, levels: list[int]) -> float:
    """Average over random balanced tables, to judge a discrepancy against."""
    rng = np.random.RandomState(0)
    columns = [np.repeat(np.arange(1, q + 1), runs // q) for q in levels]
    return float(
        np.mean(
            [
                discrepancy(np.column_stack([rng.permutation(c) for c in columns]), levels)
                for _ in range(100)
            ]
        )
    )


def _coordinates(columns: list[list[Any]], parsed: Parsed) -> np.ndarray:
    """Coded columns for distances. Two different categories are as far apart as low and high."""
    parts = []
    for column, (scale, levels) in zip(columns, parsed, strict=True):
        if scale is not None:
            parts.append(np.array(column, dtype=float)[:, None])
        else:
            assert levels is not None
            parts.append(
                np.array([[value == level for level in levels] for value in column]) * np.sqrt(2)
            )
    return np.column_stack(parts)


def _distances(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.sqrt(np.maximum(((a[:, None] - b[None]) ** 2).sum(axis=2), 0))


def constrained_points(
    constraints: list[Constraint], names: list[str], parsed: Parsed, runs: int
) -> tuple[list[list[Any]], float, float]:
    """Coded columns of the points, their energy distance to the region, and a random design's."""
    sample = region_sample(constraints, names, parsed, 2**12)
    # Settings in tenths of a coded unit are easier to batch.
    grid = [
        column if levels is not None else [round(value, 1) + 0.0 for value in column]
        for column, (_, levels) in zip(sample, parsed, strict=True)
    ]
    rows = list(dict.fromkeys(zip(*grid, strict=True)))
    if rows:
        actual = {}
        for name, column, (scale, _) in zip(names, zip(*rows, strict=True), parsed, strict=True):
            actual[name] = column if scale is None else [scale.to_actual(v) for v in column]
        inside = feasible(
            constraints, {name: actual[name] for c in constraints for name in c.terms}
        )
        rows = [row for row, ok in zip(rows, inside, strict=True) if ok][:1024]
    if len(rows) < runs:
        raise DOEError(
            "DOE_INFEASIBLE_DESIGN",
            f"符合限制的組合只有約 {len(rows)} 種，不足 {runs} 次試驗；"
            "請放寬限制、擴大水準範圍或減少試驗次數。",
        )
    points = _coordinates([list(column) for column in zip(*rows, strict=True)], parsed)
    region = _coordinates([column[:1024] for column in sample], parsed)
    to_region = _distances(points, region).mean(axis=1)
    between = _distances(points, points)
    spread = _distances(region, region).mean()

    def energy(chosen: list[int] | np.ndarray) -> float:
        return float(
            2 * to_region[chosen].mean() - between[np.ix_(chosen, chosen)].mean() - spread
        )

    chosen: list[int] = []
    for size in range(runs):
        score = to_region - between[:, chosen].sum(axis=1) / (size + 1)
        score[chosen] = np.inf
        chosen.append(int(np.argmin(np.round(score, 10))))
    for _ in range(50):
        before = list(chosen)
        for position in range(runs):
            others = chosen[:position] + chosen[position + 1 :]
            score = to_region - between[:, others].sum(axis=1) / runs
            score[others] = np.inf
            best = int(np.argmin(np.round(score, 10)))
            if score[best] < score[chosen[position]] - 1e-9:
                chosen[position] = best
        if chosen == before:
            break
    rng = np.random.RandomState(0)
    typical = np.mean([energy(rng.permutation(len(rows))[:runs]) for _ in range(100)])
    picked = [rows[i] for i in sorted(chosen, key=lambda i: tuple(map(str, rows[i])))]
    return [list(column) for column in zip(*picked, strict=True)], energy(chosen), float(typical)


class UniformEngine(DesignEngine):
    method_id = "D07"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        check_known(options, {"runs", "construction"})
        check_names(request.factors, minimum=2, maximum=8)
        construction = get_choice(
            options, "construction", "auto", ("auto", "u_table", "u_star", "optimized")
        )
        names = [factor["name"] for factor in request.factors]
        parsed = [parse_mixed(factor) for factor in request.factors]
        k = len(names)
        fixed = [len(levels) for _, levels in parsed if levels is not None]
        step = lcm(*fixed) if fixed else 1
        minimum = max(k + 2, 4)
        runs = get_int(options, "runs", step * -(-max(3 * k, 6) // step), minimum)
        if runs > MAX_RUNS or runs % step:
            raise DOEError(
                "DOE_INFEASIBLE_DESIGN",
                f"均勻設計的試驗次數上限為 {MAX_RUNS}"
                + (f"，且必須是 {step} 的倍數，各水準的次數才會相同。" if fixed else "。"),
                runs=runs,
            )
        check_size(options, runs)
        if fixed and construction in ("u_table", "u_star"):
            raise DOEError(
                "DOE_INVALID_INPUT",
                "有因子指定了水準時，須以搜尋方式產生（construction=optimized）；"
                "結果不是標準 U 表。",
            )
        levels = [runs if choice is None else len(choice) for _, choice in parsed]

        found: list[tuple[str, Table]] = []
        if not fixed and construction != "optimized":
            for name in ("u_table", "u_star"):
                if construction in ("auto", name):
                    table = u_table(runs, k, name == "u_star")
                    if table is not None:
                        found.append((name, table))
            if not found and construction != "auto":
                raise DOEError(
                    "DOE_INFEASIBLE_DESIGN",
                    "此試驗次數的 U 表欄數不足；請改變試驗次數，或改用搜尋方式產生。",
                    runs=runs, factors=k,
                )
        if found:
            kind, (table, generators) = min(found, key=lambda f: discrepancy(f[1][0], levels))
        else:
            kind, table, generators = "optimized", optimized_table(runs, levels), None

        points = []
        columns: list[list[Any]] = [[] for _ in names]
        for row in table.tolist():
            coded, actual = {}, {}
            for i, (name, (scale, choice), level) in enumerate(
                zip(names, parsed, row, strict=True)
            ):
                if choice is not None:
                    actual[name] = choice[level - 1]
                    if scale is not None:
                        coded[name] = scale.to_coded(actual[name])
                else:
                    assert scale is not None
                    coded[name] = float(f"{2 * (level - 1) / (runs - 1) - 1:.12g}")
                    actual[name] = scale.to_actual(coded[name])
                columns[i].append(coded.get(name, actual[name]))
            points.append(Point("uniform", coded, actual))

        uniformity: dict[str, Any] = {
            "construction": kind,
            "table": f"U{'*' if kind == 'u_star' else ''}{runs}({runs}^{k})" if generators else None,
            "generators": list(generators) if generators else None,
        }
        constraints, _ = select(request.constraints, names)
        extra = []
        if construction == "auto" and not all(feasible(constraints, p.actual) for p in points):
            columns, energy, typical = constrained_points(constraints, names, parsed, runs)
            points = []
            for row in zip(*columns, strict=True):
                actual = {
                    name: value if scale is None else scale.to_actual(value)
                    for name, value, (scale, _) in zip(names, row, parsed, strict=True)
                }
                coded = {
                    name: value
                    for name, value, (scale, _) in zip(names, row, parsed, strict=True)
                    if scale is not None
                }
                points.append(Point("uniform", coded, actual))
            uniformity = {
                "construction": "constrained", "table": None, "generators": None,
                "energy_distance": energy, "random_energy_distance": typical,
                "max_correlation": largest_correlation(_coordinates(columns, parsed)),
            }
            extra = ["因為有限制，試驗點只分布在可行範圍內，各水準的試驗次數不一定相同。"]
        else:
            uniformity |= {
                "centered_l2": discrepancy(table, levels),
                "wrap_around_l2": discrepancy(table, levels, "WD"),
                "random_centered_l2": random_discrepancy(runs, levels),
                "max_correlation": largest_correlation(table),
            }
        model, diagnostics, warnings = self._suggest(
            names, columns, [scale is None for scale, _ in parsed], options
        )
        return assemble(
            self.method_id,
            request,
            points,
            {
                "suggested_model": model,
                "uniformity": uniformity,
                "diagnostics": diagnostics,
            },
            ["均勻設計不保證因子之間正交，解讀係數時請看 VIF。", *extra, *warnings],
        )

    @staticmethod
    def _suggest(
        names: list[str], columns: list[list[Any]], categorical: list[bool], options: dict
    ) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
        """The richest model that still leaves some residual degrees of freedom."""
        replicates = get_int(options, "replicates", 1, 1)
        blocks = replicates if options.get("blocking") else 1
        rows = [[str(v) for v in row] for row in zip(*columns, strict=True)]
        cells = np.unique(np.array(rows), axis=0, return_inverse=True)[1].reshape(-1, 1)
        for model, interactions in (("quadratic", True), ("quadratic", False), ("linear", False)):
            x = model_matrix(names, columns, categorical, model, interactions)
            simplest = model == "linear"
            if simplest or (
                len(x) - x.shape[1] >= 3 and model_rank(x) == x.shape[1]
            ):
                break
        diagnostics, warnings = model_diagnostics(
            x, cells.astype(float), replicates, blocks, model=model, advice="請增加試驗次數。"
        )
        if not interactions:
            text = "二次模型但不含交互作用" if model == "quadratic" else "一次模型"
            warnings.insert(
                0,
                f"試驗次數不足以估計含交互作用的二次模型，建議使用{text}；"
                "或增加試驗次數，或在分析時只選擇重要的交互作用。",
            )
        return {"type": model, "include_interactions": interactions}, diagnostics, warnings
