"""Actual proportions of each batch, recorded next to the settings the design asked for."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.doe_engine.errors import DOEError
from app.models import Batch, BatchMix, Design, DesignRun, Experiment

# Farther than this from the plan (in coded units) is more likely a typing error.
LARGE_DEVIATION = 0.5
# Rounding allowed in the sum of recorded components, relative to the total.
MIX_TOLERANCE = 0.005


@dataclass(frozen=True)
class Blend:
    """The components of a mixture and what they add up to."""

    total: float
    components: list[str]

    def added(self, actual: Mapping[str, Any]) -> float:
        return sum(actual[name] for name in self.components)

    def scaled(self, actual: dict[str, Any]) -> dict[str, Any]:
        """Scale the components to the total: only proportions matter. Others stay as they are."""
        added = self.added(actual)
        if abs(added - self.total) <= 1e-9 * self.total:
            return actual
        return actual | {name: actual[name] * self.total / added for name in self.components}


def find_blend(details: Mapping[str, Any], names: list[str]) -> Blend | None:
    """From the details of a design or the result of an analysis; None if not a mixture."""
    mixture = details.get("mixture")
    return Blend(mixture["total"], mixture.get("components", names)) if mixture else None


def design_blend(design: Design) -> Blend | None:
    return find_blend(design.details, [factor["name"] for factor in design.factors])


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


def check_factors(
    actual: dict[str, float], coding: dict[str, Any], where: str, blend: Blend | None = None
) -> None:
    if set(actual) != set(coding):
        raise DOEError(
            "DOE_INVALID_INPUT", "請提供每個連續因子的實際值。", batch=where, factors=list(coding)
        )
    if blend is not None:
        added, total = blend.added(actual), blend.total
        if min(actual[name] for name in blend.components) < 0 or abs(added - total) > MIX_TOLERANCE * total:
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
