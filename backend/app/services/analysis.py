"""Turn stored responses into batch-level observations and analyse them."""

import hashlib
import json
import platform
from collections.abc import Iterable
from importlib.metadata import version
from typing import Any

from app.doe_engine.errors import DOEError
from app.models import Design, DesignRun
from app.services.responses import ResponseContext
from app.statistics.descriptive import describe
from app.statistics.regression import FactorData, fit_model

ANALYSIS_VERSION = "1.1.0"


def batch_observations(rows: Iterable[ResponseContext]) -> list[dict[str, Any]]:
    """Average the specimens of each batch: the batch is the experimental unit."""
    batches: dict[int, dict[str, Any]] = {}
    for row in rows:
        batch = batches.setdefault(
            row.batch.id,
            {
                "run_order": row.run.run_order,
                "batch": row.batch.label,
                "block": row.run.block,
                "actual": row.run.actual,
                "coded": row.run.coded,
                "specimens": [],
            },
        )
        batch["specimens"].append(
            {
                "response_id": row.response.id,
                "specimen": row.specimen.label,
                "value": row.response.value,
            }
        )
    for batch in batches.values():
        values = [specimen["value"] for specimen in batch["specimens"]]
        batch["mean"] = sum(values) / len(values)
    return list(batches.values())


def _coding(runs: list[DesignRun], name: str) -> dict[str, float]:
    """Center and unit such that actual = center + unit × coded, read off the design runs."""
    low = min(runs, key=lambda run: run.coded[name])
    high = max(runs, key=lambda run: run.coded[name])
    span = high.coded[name] - low.coded[name]
    unit = (high.actual[name] - low.actual[name]) / span
    return {"center": low.actual[name] - unit * low.coded[name], "unit": unit}


def analyse(
    design: Design, observations: list[dict[str, Any]], *, quadratic: bool, interactions: bool
) -> dict[str, Any]:
    factors = [
        FactorData(name, [row["actual"][name] for row in observations], categorical=True)
        if factor.get("type") == "categorical"
        else FactorData(name, [row["coded"][name] for row in observations])
        for factor in design.factors
        for name in [factor["name"]]
    ]
    result = fit_model(
        factors,
        [row["mean"] for row in observations],
        [json.dumps(row["actual"], sort_keys=True) for row in observations],
        [row["block"] for row in observations],
        quadratic=quadratic,
        interactions=interactions,
    )
    result["descriptive"] = describe(
        [[specimen["value"] for specimen in row["specimens"]] for row in observations]
    )
    result["coding"] = {
        factor.name: _coding(design.runs, factor.name)
        for factor in factors
        if not factor.categorical
    }

    present = {row["run_order"] for row in observations}
    missing = [run.run_order for run in design.runs if run.run_order not in present]
    if missing:
        result["warnings"].append(f"有 {len(missing)} 個試驗組合沒有數據，分析未包含這些組合。")
    result["missing_runs"] = missing
    if len({len(row["specimens"]) for row in observations}) > 1:
        result["warnings"].append("各拌次的試體數不同；分析以拌次平均值等權重計算。")
    return result


def package_versions() -> dict[str, Any]:
    return {
        "python": platform.python_version(),
        "packages": {name: version(name) for name in ("numpy", "scipy", "statsmodels")},
    }


def trace(design: Design, observations: list[dict[str, Any]]) -> dict[str, Any]:
    canonical = json.dumps(observations, sort_keys=True, ensure_ascii=False)
    return {
        "analysis_version": ANALYSIS_VERSION,
        "design_engine_version": design.engine_version,
        "algorithm": "OLS",
        "observation_unit": "batch_mean",
        "categorical_coding": "sum_to_zero",
        "sum_of_squares": "adjusted (type III)",
        "input_data_hash": "sha256:" + hashlib.sha256(canonical.encode()).hexdigest(),
        **package_versions(),
    }


def select_age(rows: list[ResponseContext], age_days: float | None) -> float:
    ages = sorted({row.response.age_days for row in rows})
    if not ages or (age_days is not None and age_days not in ages):
        raise DOEError(
            "DOE_NOT_FOUND", "沒有符合的試驗數據。", age_days=age_days, available_ages=ages
        )
    if age_days is None and len(ages) > 1:
        raise DOEError(
            "DOE_INVALID_INPUT", "此反應值有多個齡期，請指定 age_days。", available_ages=ages
        )
    return ages[0] if age_days is None else age_days
