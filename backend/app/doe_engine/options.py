"""Validation of design options. Unknown options are rejected, never silently ignored."""

from typing import Any

from app.doe_engine.errors import DOEError

COMMON_OPTIONS = {"replicates", "randomize", "blocking", "max_runs"}
RUN_LIMIT = 10_000


def check_known(options: dict[str, Any], extra: set[str]) -> None:
    unknown = sorted(set(options) - COMMON_OPTIONS - extra)
    if unknown:
        raise DOEError("DOE_INVALID_INPUT", "不支援的設計選項。", unknown_options=unknown)


def get_int(options: dict[str, Any], name: str, default: int, minimum: int) -> int:
    value = options.get(name, default)
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise DOEError(
            "DOE_INVALID_INPUT", "選項必須是不小於下限的整數。",
            option=name, value=value, minimum=minimum,
        )
    return value


def get_choice(options: dict[str, Any], name: str, default: Any, choices: tuple) -> Any:
    value = options.get(name, default)
    if value not in choices:
        raise DOEError(
            "DOE_INVALID_INPUT", "選項值不合法。", option=name, value=value, choices=list(choices)
        )
    return value


def check_size(options: dict[str, Any], base_runs: int) -> None:
    """Reject oversized designs before any matrix is built."""
    replicates = get_int(options, "replicates", 1, 1)
    max_runs = get_int(options, "max_runs", RUN_LIMIT, 1)
    if max_runs > RUN_LIMIT:
        raise DOEError(
            "DOE_INVALID_INPUT", "max_runs 超過系統上限。", max_runs=max_runs, limit=RUN_LIMIT
        )
    if base_runs * replicates > max_runs:
        raise DOEError(
            "DOE_INFEASIBLE_DESIGN", "所需試驗次數超過上限。",
            required_runs=base_runs * replicates, max_runs=max_runs,
        )
