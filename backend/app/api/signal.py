from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.analysis import public_observations, select_rows
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.db.base import as_utc
from app.models import Design, SignalAnalysis
from app.schemas.signal import SignalCreate, SignalRead, SignalSummary
from app.services.analysis import batch_observations, trace
from app.services.mixes import current_mixes
from app.services.signal import analyse_signal

router = APIRouter(prefix="/signal-to-noise", tags=["analysis"])


def _summary_fields(row: SignalAnalysis) -> dict[str, Any]:
    return {
        "signal_id": public_id(SignalAnalysis, row.id),
        "design_id": public_id(Design, row.design_id),
        "response": row.response,
        "age_days": row.age_days,
        "goal": row.request["goal"],
        "created_at": as_utc(row.created_at),
        "created_by": row.author,
    }


def _read(row: SignalAnalysis) -> SignalRead:
    return SignalRead(
        **_summary_fields(row), request=row.request, trace=row.trace, result=row.result
    )


@router.post("", status_code=201)
def create_signal_analysis(body: SignalCreate, session: SessionDep) -> SignalRead:
    """Taguchi analysis by factor level. It always uses the settings of the design."""
    row = build_signal_analysis(body, session)
    session.add(row)
    session.commit()
    return _read(row)


def build_signal_analysis(body: SignalCreate, session: SessionDep) -> SignalAnalysis:
    """Analyse without storing."""
    design = get_by_public_id(session, Design, body.design_id)
    rows, age_days = select_rows(session, design, body.response, body.age_days, body.exclude)
    observations = public_observations(batch_observations(design, rows, {}))
    result = analyse_signal(design, observations, body.goal)
    if body.exclude:
        result["warnings"].append(f"依使用者指定排除 {len(body.exclude)} 筆數據。")
    measured = current_mixes(session, design).keys() & {row.batch.id for row in rows}
    if measured:
        result["warnings"].append(
            f"有 {len(measured)} 個拌次登錄了實際配比；S/N 比分析以設計水準計算，沒有使用實際配比。"
        )
    return SignalAnalysis(
        design_id=design.id,
        response=body.response,
        age_days=age_days,
        request=body.model_dump() | {"use_actual_settings": False},
        trace=trace(design, observations)
        | {"algorithm": "signal-to-noise ratio; level averages", "sum_of_squares": "orthogonal"},
        data=observations,
        result=result,
    )


@router.get("")
def list_signal_analyses(
    design_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[SignalSummary]:
    design = get_by_public_id(session, Design, design_id)
    query = select(SignalAnalysis).where(SignalAnalysis.design_id == design.id)
    rows = session.scalars(query.order_by(SignalAnalysis.id).limit(limit).offset(offset))
    return [SignalSummary(**_summary_fields(row)) for row in rows]


@router.get("/{signal_id}")
def get_signal_analysis(signal_id: str, session: SessionDep) -> SignalRead:
    return _read(get_by_public_id(session, SignalAnalysis, signal_id))
