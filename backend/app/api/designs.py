from math import isclose
from typing import Annotated, Any, NamedTuple

from fastapi import APIRouter, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select

from app.api.access import read_only
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.db.base import as_utc
from app.doe_engine.assembly import ENGINE_VERSION
from app.doe_engine.base import DesignRequest, DesignResult
from app.doe_engine.constraints import check_against_factors, parse_constraint
from app.doe_engine.errors import DOEError
from app.doe_engine.registry import NAMES, generate_design, resolve_method
from app.models import Design, DesignRun, Factor, FactorConstraint, Project
from app.schemas.constraint import ConstraintCreate
from app.schemas.design import (
    DesignCheck,
    DesignCreate,
    DesignPreview,
    DesignRead,
    DesignSummary,
    DesignValidation,
    RunRead,
)
from app.schemas.experiment import WorksheetData
from app.schemas.factor import FactorCreate
from app.schemas.recommendation import RecommendationRequest, RecommendationResult
from app.services.recommendation import Recommender
from app.services.worksheet import MAX_BYTES, build_worksheet, read_worksheet

router = APIRouter(prefix="/designs", tags=["designs"])
doe_router = APIRouter(prefix="/doe", tags=["designs"])

_RUN_FIELDS = tuple(RunRead.model_fields)
_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class Generated(NamedTuple):
    method_id: str
    factors: list[dict[str, Any]]
    options: dict[str, Any]
    result: DesignResult
    constraints: list[dict[str, Any]]


def _summary_fields(design: Design) -> dict[str, Any]:
    return {
        "design_id": public_id(Design, design.id),
        "project_id": public_id(Project, design.project_id),
        "method_id": design.method_id,
        "method": NAMES[design.method_id],
        "design_size": design.design_size,
        "random_seed": design.details["random_seed"],
        "engine_version": design.engine_version,
        "created_at": as_utc(design.created_at),
        "created_by": design.author,
    }


def _stored_runs(design: Design) -> list[dict[str, Any]]:
    return [{field: getattr(run, field) for field in _RUN_FIELDS} for run in design.runs]


def _same(stored: Any, made: Any) -> bool:
    """Equal, except that computers may differ in the last digits of a number."""
    if isinstance(stored, dict) and isinstance(made, dict):
        return stored.keys() == made.keys() and all(_same(stored[k], made[k]) for k in stored)
    if isinstance(stored, float) or isinstance(made, float):
        numbers = isinstance(stored, (int, float)) and isinstance(made, (int, float))
        return numbers and isclose(stored, made, rel_tol=1e-9, abs_tol=1e-9)
    return bool(stored == made)


def _design_read(design: Design, session: SessionDep) -> DesignRead:
    return DesignRead(
        **_summary_fields(design),
        role=session.info["project_role"],
        factors=design.factors,
        options=design.options,
        constraints=design.constraints or [],
        details=design.details,
        warnings=design.details["warnings"],
        design_matrix=_stored_runs(design),
    )


def _project_factors(session: SessionDep, project: Project) -> list[dict[str, Any]]:
    query = select(Factor).where(Factor.project_id == project.id).order_by(Factor.id)
    return [
        {
            field: value
            for field in FactorCreate.model_fields
            if (value := getattr(factor, field)) is not None
        }
        for factor in session.scalars(query)
    ]


def _constraints(
    session: SessionDep,
    project: Project,
    given: list[ConstraintCreate] | None,
    factors: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """The constraints that concern these factors, from the request or else the project."""
    names = {factor["name"] for factor in factors}
    if given is not None:
        rows = [item.model_dump() for item in given]
        unknown = [row for row in rows if not names & set(row["terms"])]
        if unknown:
            raise DOEError(
                "DOE_INVALID_INPUT", "限制中沒有任何選入設計的因子。",
                factors=list(unknown[0]["terms"]),
            )
    else:
        query = select(FactorConstraint).where(FactorConstraint.project_id == project.id)
        rows = [row.as_dict() for row in session.scalars(query.order_by(FactorConstraint.id))]
        rows = [row for row in rows if names & set(row["terms"])]
    for row in rows:
        if set(row["terms"]) <= names:
            check_against_factors(parse_constraint(row), factors)
    return rows


def _check_model_order(method_id: str, model_order: int | None) -> None:
    allowed = (None, 2) if method_id in ("D09", "D10") else (None,)
    if model_order not in allowed:
        raise DOEError(
            "DOE_MODEL_INVALID",
            "此設計方法不支援指定的模型階數。",
            method=NAMES[method_id],
            model_order=model_order,
        )


def _generate(body: DesignCreate, session: SessionDep) -> tuple[Project, Generated]:
    project = get_by_public_id(session, Project, body.project_id)
    method_id = resolve_method(body.method)
    _check_model_order(method_id, body.model_order)
    if body.factors is None:
        factors = _project_factors(session, project)
    else:
        factors = [factor.model_dump(exclude_none=True) for factor in body.factors]
    options = dict(body.design_options)
    seed = options.pop("random_seed", None)
    if method_id == "D03":
        # Recorded with the design: those made before this option used sorted levels.
        options.setdefault("level_order", "given")
    constraints = _constraints(session, project, body.constraints, factors)
    result = generate_design(method_id, DesignRequest(factors, options, seed, constraints))
    return project, Generated(method_id, factors, options, result, constraints)


@doe_router.post("/recommend")
@read_only
def recommend_methods(body: RecommendationRequest, session: SessionDep) -> RecommendationResult:
    """Rank the methods by fixed rules. Stores nothing; the user chooses and creates the design."""
    project = get_by_public_id(session, Project, body.project_id)
    if body.factors is None:
        factors = _project_factors(session, project)
    else:
        factors = [factor.model_dump(exclude_none=True) for factor in body.factors]
    rules = Recommender(
        factors,
        body.purpose,
        max_runs=body.max_runs,
        region_known=body.region_known,
        avoid_extremes=body.avoid_extremes,
        mixture_total=body.mixture_total,
        constraints=_constraints(session, project, body.constraints, factors),
    )
    return RecommendationResult(**rules.run())


@router.post("/preview")
@read_only
def preview_design(body: DesignCreate, session: SessionDep) -> DesignPreview:
    """Generate without saving. Posting the same body plus `random_seed` saves this design."""
    _, generated = _generate(body, session)
    metadata = generated.result.metadata
    return DesignPreview(
        design_size=metadata["design_size"],
        random_seed=metadata["random_seed"],
        constraints=generated.constraints,
        warnings=metadata["warnings"],
        details=metadata,
        design_matrix=[{"block": None, **run} for run in generated.result.runs],
    )


@router.post("", status_code=201)
def create_design(body: DesignCreate, session: SessionDep) -> DesignRead:
    project, generated = _generate(body, session)
    result = generated.result
    design = Design(
        project_id=project.id,
        method_id=generated.method_id,
        engine_version=result.metadata["engine_version"],
        design_size=result.metadata["design_size"],
        factors=generated.factors,
        options=generated.options,
        constraints=generated.constraints,
        details=result.metadata,
        runs=[DesignRun(**run) for run in result.runs],
    )
    session.add(design)
    session.commit()
    return _design_read(design, session)


@router.get("")
def list_designs(
    project_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[DesignSummary]:
    project = get_by_public_id(session, Project, project_id)
    query = select(Design).where(Design.project_id == project.id).order_by(Design.id)
    designs = session.scalars(query.limit(limit).offset(offset))
    return [DesignSummary(**_summary_fields(design)) for design in designs]


@router.get("/{design_id}")
def get_design(design_id: str, session: SessionDep) -> DesignRead:
    return _design_read(get_by_public_id(session, Design, design_id), session)


@router.post("/{design_id}/validate")
@read_only
def validate_design(design_id: str, session: SessionDep) -> DesignValidation:
    """Regenerate the design from its recorded inputs and compare it with the stored runs."""
    design = get_by_public_id(session, Design, design_id)
    stored = _stored_runs(design)
    checks = [
        DesignCheck(
            name="design_size",
            passed=len(stored) == design.design_size,
            message=f"保存 {len(stored)} 次試驗，應有 {design.design_size} 次。",
        )
    ]
    try:
        result = generate_design(
            design.method_id,
            DesignRequest(
                design.factors,
                design.options,
                design.details["random_seed"],
                design.constraints or [],
            ),
        )
        same = len(stored) == len(result.runs) and all(
            _same(old, {"block": None, **run})
            for old, run in zip(stored, result.runs, strict=True)
        )
        message = "依保存的輸入重新產生，結果一致。" if same else "與重新產生的設計矩陣不一致。"
    except DOEError as exc:
        same, message = False, f"無法重新產生設計：{exc.message}"
    if not same and design.engine_version != ENGINE_VERSION:
        message += f"設計由引擎 {design.engine_version} 產生，目前為 {ENGINE_VERSION}。"
    checks.append(DesignCheck(name="reproducible", passed=same, message=message))
    return DesignValidation(
        design_id=design_id,
        passed=all(check.passed for check in checks),
        checks=checks,
        diagnostics=design.details.get("diagnostics"),
        warnings=design.details["warnings"],
    )


@router.get("/{design_id}/worksheet", response_class=Response)
def download_worksheet(
    design_id: str,
    session: SessionDep,
    batches: Annotated[int, Query(ge=1, le=20)] = 1,
    specimens: Annotated[int, Query(ge=1, le=20)] = 3,
) -> Response:
    """Excel form listing every run, batch and specimen, ready for measured values."""
    design = get_by_public_id(session, Design, design_id)
    return Response(
        build_worksheet(design, batches, specimens),
        media_type=_XLSX,
        headers={"Content-Disposition": f'attachment; filename="{design_id}.xlsx"'},
    )


@router.post(
    "/{design_id}/worksheet/read",
    openapi_extra={"requestBody": {"required": True, "content": {_XLSX: {}}}},
)
@read_only
async def read_uploaded_worksheet(
    design_id: str, request: Request, session: SessionDep
) -> WorksheetData:
    """Check a filled-in form and return its rows. Nothing is stored; import them next."""
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_BYTES:
            raise DOEError("DOE_INVALID_INPUT", "檔案過大。", limit_bytes=MAX_BYTES)

    def read() -> WorksheetData:
        design = get_by_public_id(session, Design, design_id)
        return WorksheetData(**read_worksheet(design, bytes(content)))

    return await run_in_threadpool(read)
