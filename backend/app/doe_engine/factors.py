"""Factor validation and coded/actual conversion shared by the design engines."""

import math
from dataclasses import dataclass
from typing import Any

from app.doe_engine.errors import DOEError


def is_number(value: Any) -> bool:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:  # an int too large for a float
        return False


def _clean(value: float) -> float:
    """Drop binary floating-point noise such as 0.15000000000000002."""
    return float(f"{value:.12g}")


@dataclass(frozen=True)
class ContinuousFactor:
    """A factor whose low/high settings are coded -1/+1."""

    name: str
    low: float
    high: float
    limit_min: float | None = None
    limit_max: float | None = None

    @property
    def center(self) -> float:
        return (self.low + self.high) / 2

    @property
    def half_range(self) -> float:
        return (self.high - self.low) / 2

    def to_actual(self, coded: float) -> float:
        if coded == -1:
            return self.low
        if coded == 1:
            return self.high
        return _clean(self.center + coded * self.half_range)

    def to_coded(self, actual: float) -> float:
        return _clean((actual - self.center) / self.half_range)


def check_names(factors: list[dict[str, Any]], minimum: int, maximum: int | None = None) -> None:
    count = len(factors)
    if count < minimum or (maximum is not None and count > maximum):
        raise DOEError(
            "DOE_INVALID_INPUT",
            "因子數量不在此方法支援的範圍內。",
            count=count,
            minimum=minimum,
            maximum=maximum,
        )
    seen = set()
    for factor in factors:
        name = factor.get("name")
        if not isinstance(name, str) or not name.strip():
            raise DOEError("DOE_INVALID_INPUT", "每個因子都必須有名稱。")
        if name in seen:
            raise DOEError("DOE_INVALID_INPUT", "因子名稱不可重複。", factor=name)
        seen.add(name)


def parse_continuous(factor: dict[str, Any]) -> ContinuousFactor:
    name = factor["name"]
    kind = factor.get("type", "continuous")
    if kind != "continuous":
        raise DOEError(
            "DOE_INVALID_INPUT", "此方法只適用於連續因子。", factor=name, type=kind
        )
    low, high = factor.get("low"), factor.get("high")
    if not is_number(low) or not is_number(high) or not 0 < high - low < math.inf:
        raise DOEError(
            "DOE_INVALID_FACTOR_RANGE", "因子水準範圍設定不合法。", factor=name, low=low, high=high
        )
    limit_min, limit_max = factor.get("limit_min"), factor.get("limit_max")
    for limit in (limit_min, limit_max):
        if limit is not None and not is_number(limit):
            raise DOEError("DOE_INVALID_FACTOR_RANGE", "因子可行限制必須是數值。", factor=name)
    if (limit_min is not None and low < limit_min) or (limit_max is not None and high > limit_max):
        raise DOEError(
            "DOE_INVALID_FACTOR_RANGE",
            "因子水準超出可行限制。",
            factor=name,
            low=low,
            high=high,
            limit_min=limit_min,
            limit_max=limit_max,
        )
    return ContinuousFactor(name, float(low), float(high), limit_min, limit_max)
