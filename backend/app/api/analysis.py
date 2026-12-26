from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.access import read_only
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import Analysis, BatchMix, Design, Project, ResponseValue
from app.schemas.analysis import (
    AnalysisCreate,
    AnalysisOptions,
    AnalysisRead,
    AnalysisSummary,
    Exclusion,
    InterpretationRead,
    SurfaceRead,
    SurfaceRequest,
)
from app.services.analysis import analyse, batch_observations, select_age, trace
from app.services.interpretation import interpret
from app.services.mixes import current_mixes
from app.services.prediction import response_surface
from app.services.responses import ResponseContext, fetch, responses_query

router = APIRouter(prefix="/analysis", tags=["analysis"])


def _summary_fields(analysis: Analysis) -> dict[str, Any]:
    return {
        "analysis_id": public_id(Analysis, analysis.id),
        "design_id": public_id(Design, analysis.design_id),
        "response": analysis.response,
        "age_days": analysis.age_days,
        "created_at": as_utc(analysis.created_at),
        "created_by": analysis.author,
    }


def _read(analysis: Analysis) -> AnalysisRead:
    return AnalysisRead(
        **_summary_fields(analysis),
        request=analysis.request,
        trace=analysis.trace,
        data=analysis.data,
        result=analysis.result,
    )


def _drop_sections(result: dict[str, Any], options: AnalysisOptions) -> None:
    if not options.anova:
        del result["anova"]
    if not options.lack_of_fit:
        del result["lack_of_fit"]
    if not options.cross_validation:
        del result["cross_validation"]
    if not options.residual_diagnostics:
        del result["diagnostics"]
    if not options.vif:
        for coefficient in result["coefficients"]:
            del coefficient["vif"]


def select_rows(
    session: SessionDep,
    design: Design,
    response: str,
    age_days: float | None,
    exclude: list[Exclusion],
) -> tuple[list[ResponseContext], float]:
    """The current values of one response at one age, without the excluded ones."""
    rows = fetch(session, responses_query(design).where(ResponseValue.name == response))
    age_days = select_age(rows, age_days)
    rows = [row for row in rows if row.response.age_days == age_days]
    excluded = {item.response_id for item in exclude}
    unknown = excluded - {public_id(ResponseValue, row.response.id) for row in rows}
    if unknown:
        raise DOEError(
            "DOE_INVALID_INPUT", "排除的數據不在此次分析範圍內。", response_ids=sorted(unknown)
        )
    rows = [row for row in rows if public_id(ResponseValue, row.response.id) not in excluded]
    if not rows:
        raise DOEError("DOE_INVALID_INPUT", "所有數據都被排除，無法分析。")
    return rows, age_days


def public_observations(observations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Replace primary keys by public IDs."""
    for observation in observations:
        if "mix_id" in observation:
            observation["mix_id"] = public_id(BatchMix, observation["mix_id"])
        for specimen in observation["specimens"]:
            specimen["response_id"] = public_id(ResponseValue, specimen["response_id"])
    return observations


@router.post("", status_code=201)
def create_analysis(body: AnalysisCreate, session: SessionDep) -> AnalysisRead:
    analysis = build_analysis(body, session)
    session.add(analysis)
    session.commit()
    return _read(analysis)


def build_analysis(body: AnalysisCreate, session: SessionDep) -> Analysis:
    """Fit the model without storing it."""
    design = get_by_public_id(session, Design, body.design_id)
    if body.project_id not in (None, public_id(Project, design.project_id)):
        raise DOEError("DOE_INVALID_INPUT", "設計不屬於指定的專案。", project_id=body.project_id)
    rows, age_days = select_rows(session, design, body.response, body.age_days, body.exclude)
    mixes = current_mixes(session, design) if body.use_actual_settings else {}
    observations = public_observations(batch_observations(design, rows, mixes))
    result = analyse(design, observations, body.model)
    if body.exclude:
        result["warnings"].append(f"依使用者指定排除 {len(body.exclude)} 筆數據，原因見 request。")
    _drop_sections(result, body.analysis_options)

    return Analysis(
        design_id=design.id,
        response=body.response,
        age_days=age_days,
        request=body.model_dump(),
        trace=trace(design, observations),
        data=observations,
        result=result,
    )


@router.get("")
def list_analyses(
    design_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[AnalysisSummary]:
    design = get_by_public_id(session, Design, design_id)
    query = select(Analysis).where(Analysis.design_id == design.id).order_by(Analysis.id)
    analyses = session.scalars(query.limit(limit).offset(offset))
    return [AnalysisSummary(**_summary_fields(analysis)) for analysis in analyses]


@router.get("/{analysis_id}")
def get_analysis(analysis_id: str, session: SessionDep) -> AnalysisRead:
    return _read(get_by_public_id(session, Analysis, analysis_id))


@router.get("/{analysis_id}/interpretation")
def get_interpretation(analysis_id: str, session: SessionDep) -> InterpretationRead:
    """The analysis in plain language, by the fixed rules in documentation/INTERPRETATION.md."""
    analysis = get_by_public_id(session, Analysis, analysis_id)
    design = session.get(Design, analysis.design_id)
    return InterpretationRead(**interpret(analysis, design.factors, design.method_id))


@router.post("/{analysis_id}/surface")
@read_only
def get_surface(analysis_id: str, body: SurfaceRequest, session: SessionDep) -> SurfaceRead:
    """Model predictions over two continuous factors, for a contour plot."""
    analysis = get_by_public_id(session, Analysis, analysis_id)
    return SurfaceRead(**response_surface(analysis, body.x, body.y, body.fixed, body.balance))
