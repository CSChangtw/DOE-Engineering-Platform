from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.access import read_only
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import Analysis, BatchMix, Design, Optimization, ResponseValue
from app.schemas.optimization import (
    Criterion,
    EvaluateRequest,
    OptimizationCreate,
    OptimizationRead,
    OptimizationSummary,
    Solution,
)
from app.services.analysis import package_versions
from app.services.mixes import design_mixes
from app.services.optimization import OPTIMIZATION_VERSION, DesignOptimizer, model_warnings
from app.services.responses import fetch, responses_query

router = APIRouter(prefix="/optimization", tags=["optimization"])


def _summary_fields(row: Optimization) -> dict[str, Any]:
    solution = row.result["solution"]
    return {
        "optimization_id": public_id(Optimization, row.id),
        "design_id": public_id(Design, row.design_id),
        "created_at": as_utc(row.created_at),
        "created_by": row.author,
        "criteria": [item["name"] for item in solution["criteria"]],
        "desirability": solution["desirability"],
    }


def _read(row: Optimization) -> OptimizationRead:
    return OptimizationRead(
        **_summary_fields(row), request=row.request, trace=row.trace, **row.result
    )


def _load_analyses(
    session: SessionDep, criteria: list[Criterion], design: Design
) -> dict[str, Analysis]:
    analyses = {}
    for criterion in criteria:
        if criterion.analysis_id is not None:
            analysis = get_by_public_id(session, Analysis, criterion.analysis_id)
            if analysis.design_id != design.id:
                raise DOEError(
                    "DOE_INVALID_INPUT", "分析不屬於此設計。", analysis_id=criterion.analysis_id
                )
            analyses[criterion.analysis_id] = analysis
    if not analyses:
        raise DOEError("DOE_INVALID_INPUT", "至少需要一個以試驗數據分析的項目。")
    return analyses


def load_optimizer(
    session: SessionDep, row: Optimization
) -> tuple[DesignOptimizer, dict[str, Analysis]]:
    """Rebuild the optimizer of a stored optimization, with the analyses it uses."""
    request = OptimizationCreate(**row.request)
    design = session.get(Design, row.design_id)
    analyses = _load_analyses(session, request.criteria, design)
    return DesignOptimizer(request.criteria, analyses), analyses


@router.post("", status_code=201)
def create_optimization(body: OptimizationCreate, session: SessionDep) -> OptimizationRead:
    design = get_by_public_id(session, Design, body.design_id)
    analyses = _load_analyses(session, body.criteria, design)
    optimizer = DesignOptimizer(body.criteria, analyses)
    result = optimizer.optimize(body.factor_limits, body.confirmation_batches, body.random_seed)

    current = {
        public_id(ResponseValue, row.response.id)
        for row in fetch(session, responses_query(design))
    }
    mixes = {
        (run.run_order, batch.label): public_id(BatchMix, mix.id)
        for mix, batch, run in design_mixes(session, design)
    }
    for key, analysis in analyses.items():
        label = next(
            name
            for name, criterion in zip(optimizer.labels, body.criteria, strict=True)
            if criterion.analysis_id == key
        )
        result["warnings"] += model_warnings(label, analysis)
        used = {s["response_id"] for row in analysis.data for s in row["specimens"]}
        if used - current:
            result["warnings"].append(f"「{label}」所用的數據後來有更正，請重新分析後再最佳化。")
        if analysis.request.get("use_actual_settings", True) and any(
            mixes.get((row["run_order"], row["batch"])) != row.get("mix_id")
            for row in analysis.data
        ):
            result["warnings"].append(
                f"「{label}」分析後，實際配比有新增或更正，請重新分析後再最佳化。"
            )

    row = Optimization(
        design_id=design.id,
        request=body.model_dump(),
        trace={
            "optimization_version": OPTIMIZATION_VERSION,
            "algorithm": "desirability; differential evolution + Nelder-Mead",
            "random_seed": body.random_seed,
            "input_data_hashes": {
                key: analysis.trace["input_data_hash"] for key, analysis in analyses.items()
            },
            **package_versions(),
        },
        result=result,
    )
    session.add(row)
    session.commit()
    return _read(row)


@router.get("")
def list_optimizations(
    design_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[OptimizationSummary]:
    design = get_by_public_id(session, Design, design_id)
    query = select(Optimization).where(Optimization.design_id == design.id)
    rows = session.scalars(query.order_by(Optimization.id).limit(limit).offset(offset))
    return [OptimizationSummary(**_summary_fields(row)) for row in rows]


@router.get("/{optimization_id}")
def get_optimization(optimization_id: str, session: SessionDep) -> OptimizationRead:
    return _read(get_by_public_id(session, Optimization, optimization_id))


@router.post("/{optimization_id}/evaluate")
@read_only
def evaluate_settings(
    optimization_id: str, body: EvaluateRequest, session: SessionDep
) -> Solution:
    """Predict at other settings, e.g. the solution rounded to batchable proportions."""
    row = get_by_public_id(session, Optimization, optimization_id)
    optimizer, _ = load_optimizer(session, row)
    point, combination = optimizer.locate(body.settings)
    batches = row.request["confirmation_batches"]
    return Solution(**optimizer.describe(point, combination, batches))
