"""Turn stored responses into batch-level observations and analyse them."""

import hashlib
import json
import platform
from collections.abc import Iterable
from importlib.metadata import version
from typing import Any

from app.doe_engine.errors import DOEError
from app.models import BatchMix, Design
from app.schemas.analysis import ModelSpec
from app.services.mixes import continuous_coding, design_blend
from app.services.responses import ResponseContext
from app.statistics.descriptive import describe
from app.statistics.regression import DEGREES, FactorData, fit_model
from app.statistics.surface import canonical_analysis, steepest_path

ANALYSIS_VERSION = "1.6.0"


def batch_observations(
    design: Design, rows: Iterable[ResponseContext], mixes: dict[int, BatchMix]
) -> list[dict[str, Any]]:
    """Average the specimens of each batch: the batch is the experimental unit.

    Batches with a recorded mix get its actual settings, and keep the design's as `planned`.
    """
    coding, blend = continuous_coding(design), design_blend(design)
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
    for key in batches.keys() & mixes.keys():
        batch, actual = batches[key], mixes[key].actual
        if blend is not None:
            actual = blend.scaled(actual)
        batch["planned"] = {"actual": batch["actual"], "coded": batch["coded"]}
        batch["mix_id"] = mixes[key].id
        batch["coded"] = {
            # An unchanged setting keeps its exact coded value, so replicates stay replicates.
            name: coded
            if name not in coding or actual[name] == batch["actual"][name]
            else (actual[name] - coding[name]["center"]) / coding[name]["unit"]
            for name, coded in batch["coded"].items()
        }
        batch["actual"] = batch["actual"] | actual
    return list(batches.values())


def _model_options(design: Design, model: ModelSpec) -> dict[str, Any]:
    if (blend := design_blend(design)) is not None:
        combined = len(blend.components) < len(design.factors)
        if combined and model.interactions is not None:
            raise DOEError(
                "DOE_MODEL_INVALID", "配方與製程合併設計只能選擇全部納入或不納入交互作用。"
            )
        if not combined and (not model.include_interactions or model.interactions is not None):
            raise DOEError(
                "DOE_MODEL_INVALID", "配方模型的混合項由模型階數決定，不可另外指定交互作用。"
            )
        if model.type == "cubic":
            raise DOEError("DOE_MODEL_INVALID", "配方設計請使用特殊三次模型。")
        return {"mixture": model.type, "interactions": model.include_interactions}
    if model.type == "special_cubic":
        raise DOEError("DOE_MODEL_INVALID", "特殊三次模型只適用於配方設計。")
    if model.interactions is not None and not model.include_interactions:
        raise DOEError("DOE_MODEL_INVALID", "不含交互作用時，不可另外指定交互作用。")
    return {
        "degree": DEGREES[model.type],
        "interactions": model.include_interactions
        if model.interactions is None
        else model.interactions,
    }


def _alias_warnings(design: Design, terms: list[str]) -> list[str]:
    """What else the fitted effects of a fractional design may stand for."""
    notes = []
    for chain in design.details.get("alias_chains", []):
        for term in set(chain) & set(terms):
            others = [effect for effect in chain if effect != term]
            if others:
                notes.append((terms.index(term), f"{term} 與 {'、'.join(others)}"))
    if not notes:
        return []
    listed = "；".join(note for _, note in sorted(notes))
    return [f"部分因子設計無法分辨互相混淆的效應，係數是它們的總和：{listed}。"]


def analyse(
    design: Design, observations: list[dict[str, Any]], model: ModelSpec
) -> dict[str, Any]:
    coding, blend = continuous_coding(design), design_blend(design)
    options = _model_options(design, model)

    def fit(settings: list[dict[str, Any]]) -> dict[str, Any]:
        factors = [
            FactorData(
                name,
                [row["coded"][name] for row in settings],
                component=blend is not None and name in blend.components,
            )
            if name in coding
            else FactorData(name, [row["actual"][name] for row in settings], categorical=True)
            for name in (factor["name"] for factor in design.factors)
        ]
        return fit_model(
            factors,
            [row["mean"] for row in observations],
            [json.dumps(row["actual"], sort_keys=True) for row in settings],
            [row["block"] for row in observations],
            **options,
        )

    measured = sum("planned" in row for row in observations)
    if measured:
        # Small batching deviations can make a term look estimable that the design cannot
        # support, such as a square of a two-level factor. The plan itself must support it.
        planned = fit([row.get("planned", row) for row in observations])
    result = fit(observations)
    if measured:
        lost = [
            (item["lack_of_fit"]["pure_error"] or {"df": 0})["df"] for item in (planned, result)
        ]
        if lost[1] < lost[0]:
            result["warnings"].append(
                f"部分重複拌次的實際配比不同，不再是完全相同的條件；純誤差自由度由 {lost[0]} "
                f"減為 {lost[1]}。"
            )
    result["measured_batches"] = measured
    result["descriptive"] = describe(
        [[specimen["value"] for specimen in row["specimens"]] for row in observations]
    )
    result["coding"] = coding
    constraints = design.details.get("constraints", [])
    if constraints:
        result["constraints"] = constraints
    if blend is not None:
        result["mixture"] = design.details["mixture"]
    elif model.type == "quadratic":
        result["canonical"] = canonical_analysis(result, observations, constraints)
    elif model.type == "linear":
        result["steepest"] = steepest_path(result, observations, design.factors, constraints)
    result["warnings"] += _alias_warnings(design, result["terms"])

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
