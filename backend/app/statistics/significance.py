"""One rule for calling a p-value significant."""

ALPHA = 0.05
# A p-value of exactly 0.05 can come out as 0.04999999999999998.
_ROUNDING = 1e-9


def is_significant(p: float | None) -> bool:
    return p is not None and p < ALPHA - _ROUNDING
