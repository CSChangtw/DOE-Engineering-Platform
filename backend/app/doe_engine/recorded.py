"""D00 Runs that were planned elsewhere, such as a finished or published experiment.

The user gives every run's settings. Nothing is generated, moved, or randomized.
"""

from itertools import combinations
from typing import Any

import numpy as np

from app.doe_engine.assembly import ENGINE_VERSION
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import ContinuousFactor, check_names, is_number
from app.doe_engine.full_factorial import factor_levels
from app.doe_engine.options import check_size

# Residual degrees of freedom wanted before a larger model is suggested.
_RESIDUAL_DF = 3


def _settings(row: Any, number: int, levels: dict[str, list[Any]]) -> dict[str, Any]:
    if not isinstance(row, dict) or set(row) != set(levels):
        raise DOEError(
            "DOE_INVALID_INPUT", f"第 {number} 組必須填寫每個因子的值，且不可有其他欄位。",
            run=number, factors=list(levels),
        )
    actual = {}
    for name, known in levels.items():
        value = row[name]
        if is_number(known[0]):
            if not is_number(value):
                raise DOEError(
                    "DOE_INVALID_INPUT", f"第 {number} 組的「{name}」必須是數值。",
                    run=number, value=value,
                )
            value = float(value)
        elif value not in known:
            raise DOEError(
                "DOE_INVALID_INPUT", f"第 {number} 組的「{name}」不是已設定的水準。",
                run=number, value=value, levels=known,
            )
        actual[name] = value
    return actual


def _columns(
    runs: list[dict[str, Any]], levels: dict[str, list[Any]], quadratic: bool, crossed: bool
) -> np.ndarray:
    """Model matrix: intercept, main effects, and optionally interactions and squares."""
    main, squares = [], []
    for name, known in levels.items():
        if name in runs[0]["coded"]:
            column = np.array([run["coded"][name] for run in runs])
            main.append([column])
            squares.append(column**2)
        else:
            values = [run["actual"][name] for run in runs]
            main.append(
                [np.array([(v == x) - (v == known[-1]) for v in values], float) for x in known[:-1]]
            )
    columns = [np.ones(len(runs)), *(column for group in main for column in group)]
    if crossed:
        columns += [a * b for u, v in combinations(main, 2) for a in u for b in v]
    return np.column_stack(columns + (squares if quadratic else []))


class RecordedEngine(DesignEngine):
    method_id = "D00"

    def generate(self, request: DesignRequest) -> DesignResult:
        options = request.options
        if unknown := sorted(set(options) - {"runs"}):
            raise DOEError("DOE_INVALID_INPUT", "不支援的設計選項。", unknown_options=unknown)
        given = options.get("runs")
        if not isinstance(given, list) or len(given) < 2:
            raise DOEError("DOE_INVALID_INPUT", "請至少填寫兩組試驗配比。")
        check_size({}, len(given))
        check_names(request.factors, minimum=1)
        levels = {factor["name"]: factor_levels(factor) for factor in request.factors}
        rows = [_settings(row, number, levels) for number, row in enumerate(given, start=1)]

        used: dict[str, list[Any]] = {}
        for name, known in levels.items():
            found = {row[name] for row in rows}
            if len(found) < 2:
                raise DOEError(
                    "DOE_INVALID_INPUT",
                    f"「{name}」在所有試驗中都相同，無法分析它的影響；請不要選入這個因子。",
                    factor=name,
                )
            used[name] = (
                sorted(found) if is_number(known[0]) else [x for x in known if x in found]
            )
        scales = {
            name: ContinuousFactor(name, values[0], values[-1])
            for name, values in used.items()
            if is_number(values[0])
        }

        runs, seen = [], {}
        for number, actual in enumerate(rows, start=1):
            key = tuple(actual.values())
            seen[key] = seen.get(key, 0) + 1
            runs.append(
                {
                    "run_order": number,
                    "std_order": number,
                    "replicate": seen[key],
                    "point_type": "recorded",
                    "coded": {n: scale.to_coded(actual[n]) for n, scale in scales.items()},
                    "actual": actual,
                }
            )

        model, estimable = self._suggest(runs, used)
        warnings = [
            (
                "試驗組合由使用者登錄，不是系統產生。試驗順序為登錄的順序；若不是實際拌和順序，"
                "無法由殘差看出時間或環境的趨勢。"
            )
        ]
        if not estimable:
            warnings.append(
                "這些組合無法分開估計每個因子的影響（因子之間互相混淆，或試驗次數不足）；"
                "分析前請減少因子，或補做其他組合。"
            )
        warnings += self._outside(request.factors, levels, rows)
        return DesignResult(
            method_id=self.method_id,
            runs=runs,
            metadata={
                "engine_version": ENGINE_VERSION,
                "design_size": len(runs),
                "replicates": 1,
                "blocking": None,
                "randomize": False,
                "random_seed": None,
                "levels": used,
                "suggested_model": model,
                "warnings": warnings,
            },
        )

    def _suggest(
        self, runs: list[dict[str, Any]], levels: dict[str, list[Any]]
    ) -> tuple[dict[str, Any], bool]:
        """The largest model these runs support, and whether they support main effects at all."""
        squares = bool(runs[0]["coded"])
        for quadratic, crossed in ((True, True), (True, False), (False, True), (False, False)):
            if quadratic and not squares:
                continue
            matrix = _columns(runs, levels, quadratic, crossed)
            spare = len(runs) - matrix.shape[1]
            if spare >= _RESIDUAL_DF and np.linalg.matrix_rank(matrix) == matrix.shape[1]:
                kind = "quadratic" if quadratic else "linear"
                return {"type": kind, "include_interactions": crossed}, True
        matrix = _columns(runs, levels, False, False)
        estimable = np.linalg.matrix_rank(matrix) == matrix.shape[1]
        return {"type": "linear", "include_interactions": False}, bool(estimable)

    def _outside(
        self,
        factors: list[dict[str, Any]],
        levels: dict[str, list[Any]],
        rows: list[dict[str, Any]],
    ) -> list[str]:
        """Values outside the factor's own range are recorded, but may be typing errors."""
        notes = []
        for factor in factors:
            name = factor["name"]
            if not is_number(levels[name][0]):
                continue
            ends = [*levels[name], *(factor[k] for k in ("low", "high") if factor.get(k) is not None)]
            slack = 1e-9 * max(abs(x) for x in ends)
            found = [
                str(number)
                for number, row in enumerate(rows, start=1)
                if not min(ends) - slack <= row[name] <= max(ends) + slack
            ]
            if found:
                shown = "、".join(found[:10]) + ("等" if len(found) > 10 else "")
                notes.append(f"第 {shown} 組的「{name}」超出因子設定的範圍，請確認沒有填錯。")
        return notes
