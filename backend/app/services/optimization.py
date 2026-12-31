"""Combine stored models and formulas into one optimization problem."""

from collections.abc import Sequence
from itertools import product
from typing import Any

import numpy as np
from scipy import stats

from app.doe_engine.constraints import select
from app.doe_engine.errors import DOEError
from app.models import Analysis
from app.optimization.desirability import Goal, overall
from app.optimization.formula import parse_formula
from app.optimization.search import Problem, best_point, pareto_front
from app.schemas.optimization import Criterion, FactorLimit
from app.services.prediction import FittedModel
from app.statistics.significance import is_significant

OPTIMIZATION_VERSION = "1.3.0"
MAX_COMBINATIONS = 200


def _goal(criterion: Criterion, name: str) -> Goal:
    low, high, target = criterion.low, criterion.high, criterion.target
    if criterion.goal == "range":
        valid = (low is not None or high is not None) and (
            low is None or high is None or low <= high
        )
        message = "限制條件至少需要下限或上限，且下限不可大於上限。"
    elif criterion.goal == "target":
        valid = None not in (low, high, target) and low < target < high
        message = "目標值必須介於可接受下限與上限之間。"
    else:
        valid = None not in (low, high) and low < high
        message = "最大化與最小化需要兩個界限，且下限必須小於上限。"
    if not valid or (criterion.goal != "target" and target is not None):
        raise DOEError(
            "DOE_INVALID_INPUT", message, criterion=name, low=low, high=high, target=target
        )
    return Goal(criterion.goal, low, high, target, criterion.importance)


class DesignOptimizer:
    def __init__(
        self,
        criteria: list[Criterion],
        analyses: dict[str, Analysis],
        constraints: Sequence[dict[str, Any]] = (),
    ):
        """`analyses` maps public IDs to analyses of one design; at least one is needed.

        `constraints` limit combinations of factors; those about other factors do not apply.
        """
        self.models = {key: FittedModel(analysis) for key, analysis in analyses.items()}
        first = next(iter(self.models.values()))
        self.names, self.coding, self.blend = first.names, first.coding, first.blend
        self.continuous = [name for name in self.names if name in self.coding]
        # Which of the continuous factors are components of a mixture.
        components = self.blend.components if self.blend else []
        self.mixed = np.array([name in components for name in self.continuous], dtype=bool)
        # Every model must cover the region, in case some runs lack one of the responses.
        self.bounds = {
            name: (
                max(model.bounds[name][0] for model in self.models.values()),
                min(model.bounds[name][1] for model in self.models.values()),
            )
            for name in self.continuous
        }
        self.reach = min(model.reach for model in self.models.values())
        self.levels = {
            name: [x for x in levels if all(x in m.levels[name] for m in self.models.values())]
            for name, levels in first.levels.items()
        }

        self.constraints, _ = select(constraints, self.continuous)

        self.criteria, self.labels, self.goals, self.formulas = criteria, [], [], {}
        for index, criterion in enumerate(criteria):
            if (criterion.analysis_id is None) == (criterion.formula is None):
                raise DOEError("DOE_INVALID_INPUT", "每個項目須指定分析或公式其中之一。")
            if criterion.formula is not None:
                if criterion.name is None:
                    raise DOEError("DOE_INVALID_INPUT", "公式項目需要名稱。")
                self.formulas[index] = parse_formula(criterion.formula, self.continuous)
                label = criterion.name
            else:
                analysis = analyses[criterion.analysis_id]
                age = f"{analysis.age_days:g} 天" if analysis.age_days else "新拌"
                label = criterion.name or f"{analysis.response}（{age}）"
            self.labels.append(label)
            self.goals.append(_goal(criterion, label))
        if not any(goal.is_objective for goal in self.goals):
            raise DOEError("DOE_INVALID_INPUT", "至少需要一個最大化、最小化或目標值項目。")

    # --- Evaluation ---

    def coded(self, points: np.ndarray, combination: tuple) -> dict[str, np.ndarray]:
        settings = {name: points[:, i] for i, name in enumerate(self.continuous)}
        for name, level in zip(self.levels, combination, strict=True):
            settings[name] = np.full(len(points), level)
        return settings

    def _actual(self, points: np.ndarray) -> dict[str, np.ndarray]:
        return {
            name: self.coding[name]["center"] + self.coding[name]["unit"] * points[:, i]
            for i, name in enumerate(self.continuous)
        }

    def values(self, points: np.ndarray, combination: tuple) -> np.ndarray:
        coded, actual = self.coded(points, combination), self._actual(points)
        predicted = {key: model.predict(coded) for key, model in self.models.items()}
        return np.column_stack(
            [
                self.formulas[index](actual)
                if index in self.formulas
                else predicted[criterion.analysis_id]
                for index, criterion in enumerate(self.criteria)
            ]
        )

    def settings(self, point: np.ndarray, combination: tuple) -> dict[str, float | str]:
        actual = {k: float(f"{v[0]:.10g}") for k, v in self._actual(point[None]).items()}
        levels = dict(zip(self.levels, combination, strict=True))
        return {name: actual.get(name, levels.get(name)) for name in self.names}

    def describe(self, point: np.ndarray, combination: tuple, batches: int) -> dict[str, Any]:
        """Values, desirability and uncertainty at one point."""
        values = self.values(point[None], combination)
        if not np.isfinite(values).all():
            raise DOEError("DOE_ANALYSIS_FAILED", "公式在此組合無法計算，例如除以零。")
        coded = self.coded(point[None], combination)
        rows = []
        for index, (criterion, goal) in enumerate(zip(self.criteria, self.goals, strict=True)):
            column = values[:, index]
            value = float(column[0])
            intervals: list[list[float] | None] = [None, None, None]
            if criterion.analysis_id is not None:
                model = self.models[criterion.analysis_id]
                leverage = float(model.leverage(coded)[0])
                t = float(stats.t.ppf(0.975, model.residual_df)) * model.rmse
                # Extra variance: none for the mean, 1 for one batch, 1/m for a mean of m.
                intervals = [
                    [value - t * width, value + t * width]
                    for width in (float(np.sqrt(leverage + e)) for e in (0, 1, 1 / batches))
                ]
            rows.append(
                {
                    "name": self.labels[index],
                    "unit": criterion.unit,
                    "source": "model" if criterion.analysis_id else "formula",
                    "goal": criterion.goal,
                    "value": value,
                    "desirability": (
                        float(goal.desirability(column)[0]) if goal.is_objective else None
                    ),
                    "satisfied": bool(goal.accepts(column)[0]),
                    "mean_interval": intervals[0],
                    "batch_interval": intervals[1],
                    "confirmation_interval": intervals[2],
                }
            )
        met = all(row["satisfied"] for row in rows)
        return {
            "settings": self.settings(point, combination),
            "desirability": float(overall(self.goals, values)[0]) if met else 0.0,
            "criteria": rows,
        }

    def _risk_warnings(self, solution: dict[str, Any]) -> list[str]:
        """Say so when a single new batch could plausibly miss a limit."""
        warnings = []
        for goal, row in zip(self.goals, solution["criteria"], strict=True):
            if row["batch_interval"] is None:
                continue
            low, high = row["batch_interval"]
            below = goal.kind != "minimize" and goal.low is not None and low < goal.low
            above = goal.kind != "maximize" and goal.high is not None and high > goal.high
            if below or above:
                limits = "與".join(
                    f"{name} {value:g}"
                    for name, value, crossed in (
                        ("下限", goal.low, below), ("上限", goal.high, above)
                    )
                    if crossed
                )
                warnings.append(
                    f"「{row['name']}」單一拌次的 95% 預測區間為 {low:.4g} 至 {high:.4g}，"
                    f"超出{limits}，實際拌和可能不合格；需要餘裕時請把限制設得更嚴。"
                )
        return warnings

    # --- User input in actual units ---

    def points(self, rows: list[dict[str, float]]) -> np.ndarray:
        """Coded points of measured settings, which may lie outside the tested range."""
        if self.blend is not None:
            rows = [self.blend.scaled(row) for row in rows]
        return np.array(
            [
                [(row[n] - self.coding[n]["center"]) / self.coding[n]["unit"]
                 for n in self.continuous]
                for row in rows
            ]
        )

    def inside(self, points: np.ndarray) -> np.ndarray:
        """Whether each point is within the tested region, give or take batching tolerance."""
        slack = 0.05
        low, high = (np.array([self.bounds[n][i] for n in self.continuous]) for i in (0, 1))
        within = ((points >= low - slack) & (points <= high + slack)).all(axis=1)
        return within & (np.sqrt(self._distance(points)) <= np.sqrt(self.reach) + slack)

    def _distance(self, points: np.ndarray) -> np.ndarray:
        """Squared distance from the center; components are limited in other ways."""
        return (points[:, ~self.mixed] ** 2).sum(axis=1)

    def _code(self, name: str, value: float) -> float:
        """Code an actual value, rejecting values outside the tested range."""
        center, unit = self.coding[name]["center"], self.coding[name]["unit"]
        low, high = self.bounds[name]
        coded = (value - center) / unit
        if not low - 1e-6 <= coded <= high + 1e-6:
            raise DOEError(
                "DOE_INVALID_INPUT", "因子值超出試驗範圍。", factor=name, value=value,
                min=center + unit * low, max=center + unit * high,
            )
        return min(max(coded, low), high)

    def locate(self, settings: dict[str, float | str]) -> tuple[np.ndarray, tuple]:
        """Coded point and category levels for one full set of actual settings."""
        if set(settings) != set(self.names):
            raise DOEError("DOE_INVALID_INPUT", "請提供每個因子的值。", factors=self.names)
        for name, value in settings.items():
            if isinstance(value, str) == (name in self.coding):
                raise DOEError("DOE_INVALID_INPUT", "因子值的類型不正確。", factor=name)
            if name in self.levels and value not in self.levels[name]:
                raise DOEError(
                    "DOE_INVALID_INPUT", "類別因子沒有此水準。", factor=name,
                    levels=self.levels[name],
                )
        if self.blend is not None:
            added, total = self.blend.added(settings), self.blend.total
            if abs(added - total) > 1e-6 * total:
                raise DOEError(
                    "DOE_INVALID_INPUT",
                    f"成分合計為 {added:.6g}，必須等於配方總量 {total:g}。",
                    sum=added, total=total,
                )
        for constraint in self.constraints:
            if not constraint.holds(settings, 1e-6):
                raise DOEError(
                    "DOE_INVALID_INPUT", f"此組合不符合限制「{constraint.label}」。"
                )
        point = np.array([self._code(name, settings[name]) for name in self.continuous])
        if self._distance(point[None])[0] > self.reach * (1 + 1e-6):
            raise DOEError("DOE_INVALID_INPUT", "此組合離試驗點太遠，模型無法可靠預測。")
        return point, tuple(settings[name] for name in self.levels)

    def problem(self, limits: dict[str, FactorLimit]) -> Problem:
        unknown = sorted(set(limits) - set(self.names))
        if unknown:
            raise DOEError("DOE_INVALID_INPUT", "設計中沒有這些因子。", factors=unknown)
        low, high = [], []
        for name in self.continuous:
            limit = limits.get(name, FactorLimit())
            if limit.levels is not None:
                raise DOEError("DOE_INVALID_INPUT", "連續因子請設定上下限。", factor=name)
            low.append(self.bounds[name][0] if limit.low is None else self._code(name, limit.low))
            high.append(
                self.bounds[name][1] if limit.high is None else self._code(name, limit.high)
            )
            if low[-1] > high[-1]:
                raise DOEError(
                    "DOE_INVALID_FACTOR_RANGE", "因子範圍的下限大於上限。", factor=name,
                    low=limit.low, high=limit.high,
                )
        choices = []
        for name, levels in self.levels.items():
            limit = limits.get(name, FactorLimit())
            if limit.low is not None or limit.high is not None:
                raise DOEError("DOE_INVALID_INPUT", "類別因子請選擇水準。", factor=name)
            chosen = list(dict.fromkeys(limit.levels or levels))
            if not set(chosen) <= set(levels):
                raise DOEError(
                    "DOE_INVALID_INPUT", "類別因子沒有此水準。", factor=name, levels=levels
                )
            choices.append(chosen)
        combinations = list(product(*choices))
        if not combinations or len(combinations) > MAX_COMBINATIONS:
            raise DOEError(
                "DOE_INVALID_INPUT", "類別因子的組合數不在支援範圍。",
                count=len(combinations), limit=MAX_COMBINATIONS,
            )
        if self.blend is not None and not (
            np.array(low)[self.mixed].sum() - 1e-9 <= 1 <= np.array(high)[self.mixed].sum() + 1e-9
        ):
            raise DOEError(
                "DOE_INFEASIBLE_DESIGN", "限制後的成分範圍無法湊成配方總量，請放寬範圍。",
                total=self.blend.total,
            )
        return Problem(
            self.goals, self.values, np.array(low), np.array(high), self.reach, combinations,
            self.mixed if self.blend else None, self._linear(),
        )

    def _linear(self) -> tuple[np.ndarray, np.ndarray] | None:
        """The constraints in coded units, scaled so that violations are comparable."""
        rows, bounds = [], []
        for constraint in self.constraints:
            for terms, bound in constraint.sides():
                row = np.array(
                    [terms.get(n, 0.0) * self.coding[n]["unit"] for n in self.continuous]
                )
                offset = sum(x * self.coding[n]["center"] for n, x in terms.items())
                size = np.abs(row).sum()
                rows.append(row / size)
                bounds.append((bound - offset) / size)
        return (np.array(rows), np.array(bounds)) if rows else None

    # --- Optimization ---

    def optimize(
        self, limits: dict[str, FactorLimit], batches: int, seed: int
    ) -> dict[str, Any]:
        if not self.continuous:
            raise DOEError("DOE_INVALID_INPUT", "最佳化至少需要一個連續因子。")
        problem = self.problem(limits)
        point, combination, score = best_point(problem, seed)
        if score >= 1:
            values = self.values(point[None], combination)[0]
            raise DOEError(
                "DOE_INFEASIBLE_DESIGN",
                "試驗範圍內找不到同時符合所有限制與最低要求的組合，請放寬條件。",
                closest={
                    label: float(f"{value:.6g}") if np.isfinite(value) else None
                    for label, value in zip(self.labels, values, strict=True)
                },
            )
        solution = self.describe(point, combination, batches)
        pareto = []
        for front_point, front_combination in pareto_front(problem, seed, (point, combination)):
            values = self.values(front_point[None], front_combination)
            pareto.append(
                {
                    "settings": self.settings(front_point, front_combination),
                    "values": [float(v) for v in values[0]],
                    "desirability": float(overall(self.goals, values)[0]),
                }
            )

        warnings = self._risk_warnings(solution)
        edge = self._distance(point[None])[0] > 0.98 * self.reach
        for i, name in enumerate(self.continuous):
            tolerance = 0.01 * (self.bounds[name][1] - self.bounds[name][0])
            edge |= min(abs(point[i] - bound) for bound in self.bounds[name]) < tolerance
        if edge:
            warnings.append("建議解位於試驗範圍的邊緣，更好的組合可能在範圍外；可考慮擴大範圍再試驗。")
        if problem.linear is not None:
            matrix, bounds = problem.linear
            sides = [c.label for c in self.constraints for _ in c.sides()]
            tight = dict.fromkeys(
                label
                for label, room in zip(sides, bounds - matrix @ point, strict=True)
                if room < 0.01
            )
            if tight:
                warnings.append(
                    f"建議解剛好在限制「{'」「'.join(tight)}」的界限上，配料時不要超過。"
                )
        if solution["desirability"] > 1 - 1e-6:
            warnings.append(
                "所有目標都已完全滿足，可能有許多同樣好的組合；若要進一步區分，請提高目標。"
            )
        return {"solution": solution, "pareto": pareto, "warnings": warnings}


def model_warnings(label: str, analysis: Analysis) -> list[str]:
    """Reasons to distrust predictions from this analysis."""
    warnings = []
    result = analysis.result
    predicted = (result.get("cross_validation") or {}).get("predicted_r2")
    if predicted is not None and predicted < 0.5:
        warnings.append(f"「{label}」的預測 R² 只有 {predicted:.2f}，預測能力不足。")
    lack = (result.get("lack_of_fit") or {}).get("lack_of_fit")
    if lack and is_significant(lack["p"]):
        warnings.append(f"「{label}」的失適性顯著，模型形式可能不足以描述數據。")
    return warnings
