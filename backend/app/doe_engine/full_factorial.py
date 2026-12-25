"""D01 full factorial design: every combination of the given factor levels."""

from itertools import product
from math import prod
from typing import Any

from app.doe_engine.assembly import Point, assemble
from app.doe_engine.base import DesignEngine, DesignRequest, DesignResult
from app.doe_engine.errors import DOEError
from app.doe_engine.factors import ContinuousFactor, check_names, is_number, parse_continuous
from app.doe_engine.options import check_known, check_size, get_int


def factor_levels(factor: dict[str, Any]) -> list[Any]:
    name = factor["name"]
    kind = factor.get("type", "continuous")
    if kind not in ("continuous", "categorical"):
        raise DOEError(
            "DOE_INVALID_INPUT",
            "全因子設計只支援連續與類別因子；配方成分請使用配方設計。",
            factor=name,
            type=kind,
        )
    levels = factor.get("levels")
    if levels is None and kind == "continuous":
        parsed = parse_continuous(factor)
        return [parsed.low, parsed.high]
    if not isinstance(levels, list) or len(levels) < 2:
        raise DOEError("DOE_INVALID_INPUT", "每個因子至少需要兩個水準。", factor=name)
    if kind == "continuous":
        if not all(is_number(level) for level in levels):
            raise DOEError("DOE_INVALID_INPUT", "連續因子的水準必須是數值。", factor=name)
        levels = sorted(levels)
    elif not all(isinstance(level, str) and level.strip() for level in levels):
        raise DOEError("DOE_INVALID_INPUT", "類別因子的水準必須是非空白文字。", factor=name)
    if len(set(levels)) != len(levels):
        raise DOEError("DOE_INVALID_INPUT", "因子水準不可重複。", factor=name)
    return levels


class FullFactorialEngine(DesignEngine):
    method_id = "D01"

    def generate(self, request: DesignRequest) -> DesignResult:
        check_known(request.options, set())
        check_names(request.factors, minimum=1)
        names = [factor["name"] for factor in request.factors]
        levels = [factor_levels(factor) for factor in request.factors]
        size = prod(len(values) for values in levels)
        check_size(request.options, size)

        # Categorical factors have no numeric coding, so only continuous ones appear in `coded`.
        scales = {
            name: ContinuousFactor(name, values[0], values[-1])
            for name, values in zip(names, levels, strict=True)
            if is_number(values[0])
        }
        points = []
        for combination in product(*levels):
            actual = dict(zip(names, combination, strict=True))
            coded = {name: scale.to_coded(actual[name]) for name, scale in scales.items()}
            points.append(Point("factorial", coded, actual))

        warnings = []
        if get_int(request.options, "replicates", 1, 1) == 1:
            warnings.append("只有一次重複，無法估計純誤差；完整交互作用模型沒有殘差自由度。")
        return assemble(
            self.method_id,
            request,
            points,
            {"levels": dict(zip(names, levels, strict=True))},
            warnings,
        )
