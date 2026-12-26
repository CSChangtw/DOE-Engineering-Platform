"""Actual proportions of each batch, recorded next to the settings the design asked for."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.doe_engine.errors import DOEError
from app.models import Batch, BatchMix, Design, DesignRun, Experiment

# Farther than this from the plan (in coded units) is more likely a typing error.
LARGE_DEVIATION = 0.5
# Rounding allowed in the sum of recorded components, relative to the total.
MIX_TOLERANCE = 0.005


def design_coding(runs: list[DesignRun], name: str) -> dict[str, float]:
    """Center and unit such that actual = center + unit × coded, read off the design runs."""
    low = min(runs, key=lambda run: run.coded[name])
    high = max(runs, key=lambda run: run.coded[name])
    span = high.coded[name] - low.coded[name]
    unit = (high.actual[name] - low.actual[name]) / span
    return {"center": low.actual[name] - unit * low.coded[name], "unit": unit}


def continuous_coding(design: Design) -> dict[str, dict[str, float]]:
    return {
        factor["name"]: design_coding(design.runs, factor["name"])
        for factor in design.factors
        if factor.get("type") != "categorical"
    }


def mixture_total(design: Design) -> float | None:
    """What the components of a mixture design add up to; None for other designs."""
    return design.details["mixture"]["total"] if "mixture" in design.details else None


def to_total(actual: dict[str, float], total: float | None) -> dict[str, float]:
    """Scale a mix to the design's total: only proportions matter. Others stay as they are."""
    if total is None or abs(sum(actual.values()) - total) <= 1e-9 * total:
        return actual
    scale = total / sum(actual.values())
    return {name: value * scale for name, value in actual.items()}


def check_factors(
    actual: dict[str, float], coding: dict[str, Any], where: str, total: float | None = None
) -> None:
    if set(actual) != set(coding):
        raise DOEError(
            "DOE_INVALID_INPUT", "請提供每個連續因子的實際值。", batch=where, factors=list(coding)
        )
    if total is not None:
        added = sum(actual.values())
        if min(actual.values()) < 0 or abs(added - total) > MIX_TOLERANCE * total:
            raise DOEError(
                "DOE_INVALID_INPUT",
                f"{where}的成分合計為 {added:g}，與配方總量 {total:g} 不符；"
                "請換算成相同的總量，且不可有負值。",
                batch=where, sum=added, total=total,
            )


def deviation_warnings(
    where: str, actual: dict[str, float], planned: dict[str, Any], coding: dict[str, Any]
) -> list[str]:
    return [
        f"{where}的{name}實際值 {actual[name]:g} 與預定值 {planned[name]:g} 差距很大，"
        "請確認沒有填錯。"
        for name, code in coding.items()
        if abs(actual[name] - planned[name]) > LARGE_DEVIATION * abs(code["unit"])
    ]


def design_mixes(session: Session, design: Design) -> list[tuple[BatchMix, Batch, DesignRun]]:
    """Every version of every recorded mix, oldest first within a batch."""
    query = (
        select(BatchMix, Batch, DesignRun)
        .join(Batch, BatchMix.batch_id == Batch.id)
        .join(Experiment, Batch.experiment_id == Experiment.id)
        .join(DesignRun, Experiment.run_id == DesignRun.id)
        .where(DesignRun.design_id == design.id)
        .order_by(DesignRun.run_order, Batch.id, BatchMix.version)
    )
    return [tuple(row) for row in session.execute(query)]


def current_mixes(session: Session, design: Design) -> dict[int, BatchMix]:
    """Latest mix by batch key; later versions overwrite earlier ones."""
    return {batch.id: mix for mix, batch, _ in design_mixes(session, design)}
