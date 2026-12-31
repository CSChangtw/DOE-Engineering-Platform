"""Least-squares model fitting, ANOVA and diagnostics for designed experiments.

Every observation passed in must be one experimental unit (one independent batch).
Averaging specimens within a batch is the caller's job.

Conventions
- Continuous factors are in coded units; categorical factors and blocks use sum-to-zero
  coding, so the intercept is an average over their levels.
- Term sums of squares are adjusted (type III): the term is tested given all others.
- Mixtures use Scheffé models without an intercept. Their linear terms are tested together,
  against equal coefficients: one component cannot change while the others stay fixed.
- Process factors z combined with a mixture enter as z, or as component × z for every component
  (which contains z itself, as the components sum to one). Then the row "z" tests all of its
  slopes, and "配方×z" only whether they differ between components.
- With blocks, R² measures variation left after removing block differences.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import combinations
from math import log
from typing import Any

import numpy as np
import statsmodels.api as sm
from scipy import stats

from app.doe_engine.errors import DOEError
from app.doe_engine.rank import model_rank
from app.doe_engine.scheffe import scheffe_matrix, scheffe_terms
from app.statistics.significance import is_significant

MAX_COLUMNS = 200
# Polynomial models by name; a mixture's models are in scheffe.py.
DEGREES = {"linear": 1, "quadratic": 2, "cubic": 3}
MIXTURE_LINEAR = "線性混合"
BLEND = "配方"
# Residual sums of squares below this fraction of Σy² are rounding noise, not error.
_NOISE = 1e-22


@dataclass
class FactorData:
    name: str
    values: Sequence[Any]
    categorical: bool = False
    component: bool = False  # of a mixture


@dataclass
class Term:
    name: str
    columns: np.ndarray
    labels: list[str] = field(default_factory=list)
    # Tests of the term: a name, and the columns that stay in the model when it is removed.
    # Without any, the whole term is tested.
    tests: list[tuple[str, np.ndarray | None]] = field(default_factory=list)


def _sum_coding(name: str, values: Sequence[Any]) -> Term:
    levels = list(dict.fromkeys(values))
    data = np.array([[float(v == level) for level in levels] for v in values])
    return Term(name, data[:, :-1] - data[:, -1:], [f"{name}[{level}]" for level in levels[:-1]])


def _product(left: Term, right: Term) -> Term:
    pairs = [(i, j) for i in range(len(left.labels)) for j in range(len(right.labels))]
    columns = np.column_stack([left.columns[:, i] * right.columns[:, j] for i, j in pairs])
    labels = [f"{left.labels[i]}×{right.labels[j]}" for i, j in pairs]
    return Term(f"{left.name}×{right.name}", columns, labels)


def _check_varied(factors: list[FactorData]) -> None:
    for factor in factors:
        if len(set(factor.values)) < 2:
            raise DOEError(
                "DOE_RANK_DEFICIENT", "因子在現有數據中只有一個水準。", factor=factor.name
            )


def build_terms(
    factors: list[FactorData], degree: int, interactions: bool | list[list[str]]
) -> list[Term]:
    """Main effects, interactions, then pure powers up to `degree` of continuous factors.

    `interactions` is all, none, or a list of pairs of factor names.
    """
    _check_varied(factors)
    main = []
    for factor in factors:
        if factor.categorical:
            main.append(_sum_coding(factor.name, factor.values))
        else:
            column = np.asarray(factor.values, dtype=float).reshape(-1, 1)
            main.append(Term(factor.name, column, [factor.name]))

    def width(term: Term) -> int:
        return term.columns.shape[1]

    pairs = list(combinations(main, 2)) if interactions else []
    if isinstance(interactions, list):
        wanted = [frozenset(pair) for pair in interactions]
        possible = {frozenset((a.name, b.name)) for a, b in pairs}
        if len(set(wanted)) < len(wanted) or not set(wanted) <= possible:
            raise DOEError(
                "DOE_MODEL_INVALID", "指定的交互作用重複，或不是設計中的兩個不同因子。",
                interactions=interactions,
            )
        pairs = [(a, b) for a, b in pairs if frozenset((a.name, b.name)) in wanted]
    size = 1 + sum(map(width, main)) + sum(width(a) * width(b) for a, b in pairs)
    if size > MAX_COLUMNS:
        raise DOEError(
            "DOE_MODEL_INVALID", "模型項數過多。", model_columns=size, limit=MAX_COLUMNS
        )

    terms = main + [_product(a, b) for a, b in pairs]
    for power, mark in ((2, "²"), (3, "³")):
        if power <= degree:
            terms += [
                Term(f"{f.name}{mark}", term.columns**power, [f"{f.name}{mark}"])
                for f, term in zip(factors, main, strict=True)
                if not f.categorical
            ]
    return terms


def _mixture_terms(factors: list[FactorData], model: str) -> list[Term]:
    names = [factor.name for factor in factors]
    products = scheffe_terms(len(names), model)
    if len(products) > MAX_COLUMNS:
        raise DOEError(
            "DOE_MODEL_INVALID", "模型項數過多。", model_columns=len(products), limit=MAX_COLUMNS
        )
    columns = scheffe_matrix(np.column_stack([factor.values for factor in factors]), model)
    ones = np.ones((len(columns), 1))
    terms = [Term(MIXTURE_LINEAR, columns[:, : len(names)], names, [(MIXTURE_LINEAR, ones)])]
    for i, product in enumerate(products[len(names) :], start=len(names)):
        label = "×".join(names[j] for j in product)
        terms.append(Term(label, columns[:, [i]], [label]))
    return terms


def combined_terms(factors: list[FactorData], model: str, interactions: bool) -> list[Term]:
    """A Scheffé model for the components, with any other factors as process factors.

    `interactions` covers component × process and process × process. Models with blending terms
    also have the squares of continuous process factors.
    """
    _check_varied(factors)
    components = [factor for factor in factors if factor.component]
    process = [factor for factor in factors if not factor.component]
    terms = _mixture_terms(components, model)
    if not process:
        return terms
    blend = terms[0]
    main = build_terms(process, 1, False)
    for term in main:
        if interactions:
            crossed = _product(blend, term)
            tests = [(term.name, None), (f"{BLEND}×{term.name}", term.columns)]
            terms.append(Term(term.name, crossed.columns, crossed.labels, tests))
        else:
            terms.append(term)
    curved = 1 if model == "linear" else 2
    # Interactions between process factors, then squares.
    terms += build_terms(process, curved, interactions)[len(main) :]
    size = sum(term.columns.shape[1] for term in terms)
    if size > MAX_COLUMNS:
        raise DOEError(
            "DOE_MODEL_INVALID", "模型項數過多。", model_columns=size, limit=MAX_COLUMNS
        )
    return terms


def _inseparable(matrix: np.ndarray, labels: list[str]) -> list[str]:
    """Columns that add nothing to those before them."""
    basis = np.empty((len(matrix), 0))
    lost = []
    for column, label in zip(matrix.T, labels, strict=True):
        rest = column - basis @ (basis.T @ column)
        rest -= basis @ (basis.T @ rest)
        size = np.linalg.norm(rest)
        if size <= 1e-8 * max(np.linalg.norm(column), 1e-300):
            lost.append(label)
        else:
            basis = np.column_stack([basis, rest / size])
    return lost


def _rss(matrix: np.ndarray, y: np.ndarray) -> float:
    solution = np.linalg.lstsq(matrix, y, rcond=None)[0]
    return float(((y - matrix @ solution) ** 2).sum())


def _finite(value: Any) -> float | None:
    value = float(value)
    return value if np.isfinite(value) else None


def _pure_error(y: np.ndarray, cells: Sequence[Any], blocks: np.ndarray) -> tuple[float, int]:
    """Residual of the model with one mean per design point plus block effects.

    Cell means are removed first, so only the few block columns need solving.
    """
    _, index = np.unique(np.asarray(cells), return_inverse=True)
    counts = np.bincount(index)

    def center(column: np.ndarray) -> np.ndarray:
        return column - (np.bincount(index, weights=column) / counts)[index]

    residual = center(y)
    df = len(y) - len(counts)
    if blocks.shape[1]:
        centered = np.column_stack([center(column) for column in blocks.T])
        df -= int(np.linalg.matrix_rank(centered))
        return _rss(centered, residual), df
    return float((residual**2).sum()), df


def _f_row(source: str, ss: float, df: int, error_ms: float | None, error_df: int) -> dict:
    row = {"source": source, "df": df, "ss": ss, "ms": ss / df if df else None}
    if df and error_ms:
        f = ss / df / error_ms
        row |= {"f": f, "p": float(stats.f.sf(f, df, error_df))}
    else:
        row |= {"f": None, "p": None}
    return row


def fit_model(
    factors: list[FactorData],
    y: Sequence[float],
    cells: Sequence[str],
    blocks: Sequence[Any] | None = None,
    *,
    degree: int = 2,
    interactions: bool | list[list[str]] = True,
    mixture: str | None = None,
) -> dict[str, Any]:
    """Fit the model. `cells` labels the design point of each observation.

    `mixture` names a Scheffé model for the factors marked as components, which sum to one;
    `interactions` then says whether process factors interact (`degree` does not apply).
    """
    y = np.asarray(y, dtype=float)
    n = len(y)
    terms = (
        combined_terms(factors, mixture, bool(interactions))
        if mixture
        else build_terms(factors, degree, interactions)
    )
    has_blocks = blocks is not None and len(set(blocks)) > 1
    block = _sum_coding("區集", blocks) if has_blocks else Term("區集", np.empty((n, 0)))
    warnings: list[str] = []

    null_matrix = np.column_stack([np.ones(n), block.columns])
    base = block.columns if mixture else null_matrix
    matrix = np.column_stack([base, *(term.columns for term in terms)])
    labels = [
        *([] if mixture else ["截距"]),
        *block.labels,
        *(label for term in terms for label in term.labels),
    ]
    parameters = matrix.shape[1]
    rank = model_rank(matrix)
    if rank < parameters:
        lost = _inseparable(matrix, labels)
        shown = "、".join(lost[:6]) + (f" 等 {len(lost)} 項" if len(lost) > 6 else "")
        raise DOEError(
            "DOE_RANK_DEFICIENT",
            f"現有數據無法把這些項目與其他項目分開：{shown}。請減少模型項或補齊試驗。",
            rank=rank,
            model_columns=parameters,
        )
    residual_df = n - parameters
    if residual_df < 1:
        raise DOEError(
            "DOE_MODEL_INVALID",
            "沒有殘差自由度，無法檢定模型；請增加獨立拌次或減少模型項。",
            observations=n,
            model_columns=parameters,
        )
    noise = _NOISE * float((y**2).sum())
    null_ss = _rss(null_matrix, y)
    if null_ss <= noise:
        raise DOEError("DOE_ANALYSIS_FAILED", "反應值沒有變異，無法分析。")

    fit = sm.OLS(y, matrix).fit()
    residual_ss = float((fit.resid**2).sum())
    exact = residual_ss <= noise
    if exact:
        warnings.append(
            "模型與數據完全吻合，無法執行檢定；請確認輸入的是實測值而不是模型預測值。"
        )
    error_ms = None if exact else residual_ss / residual_df
    model_df = parameters - null_matrix.shape[1]
    model_ss = null_ss - residual_ss

    # --- ANOVA ---
    anova = []
    if has_blocks:
        block_ss = float(((y - y.mean()) ** 2).sum()) - null_ss
        anova.append(
            {"source": "區集", "df": block.columns.shape[1], "ss": block_ss,
             "ms": block_ss / block.columns.shape[1], "f": None, "p": None}
        )
    anova.append(_f_row("模型", model_ss, model_df, error_ms, residual_df))
    start = base.shape[1]
    for term in terms:
        width = term.columns.shape[1]
        others = np.delete(matrix, np.s_[start : start + width], axis=1)
        for name, kept in term.tests or [(term.name, None)]:
            reduced = others if kept is None else np.column_stack([kept, others])
            df = parameters - reduced.shape[1]
            term_ss = max(_rss(reduced, y) - residual_ss, 0.0)
            anova.append(_f_row(name, term_ss, df, error_ms, residual_df))
        start += width
    anova.append(
        {"source": "殘差", "df": residual_df, "ss": residual_ss,
         "ms": residual_ss / residual_df, "f": None, "p": None}
    )
    anova.append(
        {"source": "總和（校正）", "df": n - 1, "ss": float(((y - y.mean()) ** 2).sum()),
         "ms": None, "f": None, "p": None}
    )

    # --- Lack of fit ---
    pure_ss, pure_df = _pure_error(y, cells, block.columns)
    lack_df = residual_df - pure_df
    lack_of_fit: dict[str, Any] = {"pure_error": None, "lack_of_fit": None, "note": None}
    if pure_df:
        lack_of_fit["pure_error"] = {"df": pure_df, "ss": pure_ss, "ms": pure_ss / pure_df}
    if not pure_df:
        lack_of_fit["note"] = "沒有獨立重複的拌次，無法估計純誤差。"
    elif not lack_df:
        lack_of_fit["note"] = "相異設計點數不足，沒有失適性自由度。"
    else:
        pure_ms = None if pure_ss <= noise else pure_ss / pure_df
        lack_of_fit["lack_of_fit"] = _f_row(
            "失適性", max(residual_ss - pure_ss, 0.0), lack_df, pure_ms, pure_df
        )
        if pure_ms is None:
            lack_of_fit["note"] = "重複拌次的數值完全相同，無法執行失適性檢定。"
        elif is_significant(lack_of_fit["lack_of_fit"]["p"]):
            warnings.append("失適性顯著（p < 0.05）：模型形式可能不足以描述數據。")

    # --- Coefficients ---
    interval = fit.conf_int(0.05)
    # Components sum to one, so VIF and tests against zero mean nothing for a mixture's
    # linear terms. Slopes at a pure component can be tested, but not separated.
    untested = range(0)
    vif: list[float | None] = [None] * parameters
    if mixture:
        untested = range(base.shape[1], base.shape[1] + sum(f.component for f in factors))
    else:
        centered = matrix[:, 1:] - matrix[:, 1:].mean(axis=0)
        scale = np.sqrt((centered**2).sum(axis=0))
        vif[1:] = np.diag(np.linalg.inv((centered / scale).T @ (centered / scale))).tolist()
    coefficients = [
        {
            "term": labels[i],
            "estimate": float(fit.params[i]),
            "std_error": None if exact else float(fit.bse[i]),
            "t": None if exact or i in untested else float(fit.tvalues[i]),
            "p": None if exact or i in untested else float(fit.pvalues[i]),
            "ci_low": None if exact else float(interval[i][0]),
            "ci_high": None if exact else float(interval[i][1]),
            "vif": vif[i],
        }
        for i in range(parameters)
    ]
    if any(value is not None and value > 10 for value in vif):
        warnings.append("部分模型項的 VIF 大於 10，係數估計受共線性影響。")

    # --- Residuals and leave-one-out prediction ---
    q, _ = np.linalg.qr(matrix)
    leverage = (q**2).sum(axis=1)
    free = 1 - leverage
    estimable = free > 1e-10  # leverage 1: the point is fitted exactly by its own parameter
    with np.errstate(divide="ignore", invalid="ignore"):
        loo = np.where(estimable, fit.resid / free, np.nan)
        internal = np.where(estimable, fit.resid / np.sqrt(fit.mse_resid * free), np.nan)
        cooks = internal**2 * leverage / free / parameters
        external = internal * np.sqrt((residual_df - 1) / (residual_df - internal**2))
    if exact:
        internal = cooks = external = np.full(n, np.nan)
    # Expected normal scores for a Q-Q plot, with R's ppoints() plotting positions.
    offset = 3 / 8 if n <= 10 else 1 / 2
    ranks = stats.rankdata(fit.resid, method="ordinal")
    scores = stats.norm.ppf((ranks - offset) / (n + 1 - 2 * offset))
    observations = [
        {
            "fitted": float(fit.fittedvalues[i]),
            "residual": float(fit.resid[i]),
            "normal_score": float(scores[i]),
            "leverage": float(leverage[i]),
            "studentized": _finite(internal[i]),
            "externally_studentized": _finite(external[i]),
            "cooks_distance": _finite(cooks[i]),
        }
        for i in range(n)
    ]
    outliers = [
        i for i, row in enumerate(observations) if abs(row["externally_studentized"] or 0) > 3
    ]
    if outliers:
        warnings.append("有殘差偏大的拌次（外部標準化殘差絕對值大於 3），請查核原始紀錄。")

    normality = variance = None
    if not exact:
        if 3 <= n <= 5000:
            shapiro = stats.shapiro(fit.resid)
            normality = {
                "test": "Shapiro-Wilk",
                "statistic": float(shapiro.statistic),
                "p": float(shapiro.pvalue),
            }
        # Studentized Breusch-Pagan test of squared residuals against fitted values.
        squared = fit.resid**2
        trend = _rss(np.column_stack([np.ones(n), fit.fittedvalues]), squared)
        spread = float(((squared - squared.mean()) ** 2).sum())
        if spread > 0:
            statistic = max(n * (1 - trend / spread), 0.0)
            variance = {
                "test": "Breusch-Pagan",
                "statistic": statistic,
                "p": float(stats.chi2.sf(statistic, 1)),
            }

    press = float((loo**2).sum()) if estimable.all() else None
    if press is None:
        warnings.append("部分拌次的槓桿值為 1，無法計算交叉驗證指標。")
    return {
        "terms": [term.name for term in terms],
        "summary": {
            "observations": n,
            "parameters": parameters,
            "residual_df": residual_df,
            "rmse": float(np.sqrt(residual_ss / residual_df)),
            "r2": 1 - residual_ss / null_ss,
            "adjusted_r2": 1 - (residual_ss / residual_df) / (null_ss / (model_df + residual_df)),
            # Error variance counted as a parameter, as in R and Minitab.
            "aic": None if exact else float(fit.aic) + 2,
            "bic": None if exact else float(fit.bic) + log(n),
            "condition_number": float(np.linalg.cond(matrix)),
        },
        "anova": anova,
        "lack_of_fit": lack_of_fit,
        "coefficients": coefficients,
        "cross_validation": {
            "method": "leave_one_batch_out",
            "press": press,
            "rmse": None if press is None else float(np.sqrt(press / n)),
            "predicted_r2": None if press is None else 1 - press / null_ss,
        },
        "diagnostics": {
            "normality": normality,
            "equal_variance": variance,
            "outliers": outliers,
            "observations": observations,
        },
        "warnings": warnings,
    }
