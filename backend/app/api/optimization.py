from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.access import read_only
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.api.outdated import outdated_notes
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import Analysis, Design, FactorConstraint, Optimization
from app.schemas.optimization import (
    Criterion,
    EvaluateRequest,
    OptimizationCreate,
    OptimizationRead,
    OptimizationSummary,
    Solution,
)
from app.services.analysis import package_versions
from app.services.optimization import OPTIMIZATION_VERSION, DesignOptimizer, model_warnings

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


def optimization_read(row: Optimization) -> OptimizationRead:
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
    constraints = row.trace.get("constraints", [])
    return DesignOptimizer(request.criteria, analyses, constraints), analyses


def _constraints(session: SessionDep, design: Design) -> list[dict[str, Any]]:
    """Those of the design, which bound the tested region, and those the project has now."""
    query = select(FactorConstraint).where(FactorConstraint.project_id == design.project_id)
    current = [row.as_dict() for row in session.scalars(query.order_by(FactorConstraint.id))]
    names = {factor["name"] for factor in design.factors}
    found: list[dict[str, Any]] = []
    for item in [*(design.constraints or []), *current]:
        if set(item["terms"]) <= names and item not in found:
            found.append(item)
    return found


def prepare_optimizer(
    body: OptimizationCreate, session: SessionDep
) -> tuple[Design, dict[str, Analysis], DesignOptimizer]:
    """Check the criteria against the design and its analyses."""
    design = get_by_public_id(session, Design, body.design_id)
    analyses = _load_analyses(session, body.criteria, design)
    return design, analyses, DesignOptimizer(body.criteria, analyses, _constraints(session, design))


@router.post("", status_code=201)
def create_optimization(body: OptimizationCreate, session: SessionDep) -> OptimizationRead:
    design, analyses, optimizer = prepare_optimizer(body, session)
    result = optimizer.optimize(body.factor_limits, body.confirmation_batches, body.random_seed)

    outdated = outdated_notes(session, design, analyses)
    for key, analysis in analyses.items():
        label = next(
            name
            for name, criterion in zip(optimizer.labels, body.criteria, strict=True)
            if criterion.analysis_id == key
        )
        result["warnings"] += model_warnings(label, analysis)
        result["warnings"] += [f"「{label}」{note}後再最佳化。" for note in outdated[key]]

    row = Optimization(
        design_id=design.id,
        request=body.model_dump(),
        trace={
            "optimization_version": OPTIMIZATION_VERSION,
            "algorithm": "desirability; differential evolution + Nelder-Mead",
            "random_seed": body.random_seed,
            "constraints": [c.as_dict() for c in optimizer.constraints],
            "input_data_hashes": {
                key: analysis.trace["input_data_hash"] for key, analysis in analyses.items()
            },
            **package_versions(),
        },
        result=result,
    )
    session.add(row)
    session.commit()
    return optimization_read(row)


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
    return optimization_read(get_by_public_id(session, Optimization, optimization_id))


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
