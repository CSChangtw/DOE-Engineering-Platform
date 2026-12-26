from typing import Any

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.api.optimization import load_optimizer
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import (
    Analysis,
    Confirmation,
    ConfirmationMix,
    ConfirmationValue,
    Design,
    Optimization,
)
from app.schemas.confirmation import (
    ConfirmationCreate,
    ConfirmationMixImport,
    ConfirmationMixRead,
    ConfirmationRead,
    ConfirmationSummary,
    ConfirmationValueImport,
    ConfirmationValueRead,
)
from app.schemas.experiment import ResponseCorrection
from app.services.confirmation import evaluate, latest
from app.services.mixes import check_factors

router = APIRouter(prefix="/confirmations", tags=["confirmations"])


def _evaluate(session: SessionDep, row: Confirmation) -> dict[str, Any]:
    optimizer, analyses = load_optimizer(session, session.get(Optimization, row.optimization_id))
    return evaluate(row, optimizer, {key: item.id for key, item in analyses.items()})


def _summary_fields(row: Confirmation) -> dict[str, Any]:
    return {
        "confirmation_id": public_id(Confirmation, row.id),
        "optimization_id": public_id(Optimization, row.optimization_id),
        "design_id": public_id(Design, row.design_id),
        "created_at": as_utc(row.created_at),
        "created_by": row.author,
        "settings": row.planned["settings"],
        "planned_batches": row.batches,
    }


def confirmation_read(session: SessionDep, row: Confirmation) -> ConfirmationRead:
    mixes = {mix.id for mix in latest(row.mixes, "batch").values()}
    values = {v.id for v in latest(row.values, "analysis_id", "batch", "specimen").values()}
    return ConfirmationRead(
        **_summary_fields(row),
        **_evaluate(session, row),
        notes=row.notes,
        planned=row.planned,
        mixes=[
            ConfirmationMixRead(
                batch=mix.batch,
                actual=mix.actual,
                version=mix.version,
                correction_reason=mix.correction_reason,
                superseded=mix.id not in mixes,
                created_at=as_utc(mix.created_at),
                created_by=mix.author,
            )
            for mix in row.mixes
        ],
        values=[
            ConfirmationValueRead(
                value_id=public_id(ConfirmationValue, value.id),
                analysis_id=public_id(Analysis, value.analysis_id),
                batch=value.batch,
                specimen=value.specimen,
                value=value.value,
                version=value.version,
                correction_reason=value.correction_reason,
                superseded=value.id not in values,
                created_at=as_utc(value.created_at),
                created_by=value.author,
            )
            for value in row.values
        ],
    )


def _save(session: SessionDep, row: Confirmation, message: str) -> ConfirmationRead:
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError("DOE_CONFLICT", message) from exc
    session.refresh(row)
    return confirmation_read(session, row)


@router.post("", status_code=201)
def create_confirmation(body: ConfirmationCreate, session: SessionDep) -> ConfirmationRead:
    """Plan a confirmation test. Predictions are stored now, before results are known."""
    row = build_confirmation(body, session)
    session.add(row)
    session.commit()
    return confirmation_read(session, row)


def build_confirmation(body: ConfirmationCreate, session: SessionDep) -> Confirmation:
    """Predict without storing."""
    optimization = get_by_public_id(session, Optimization, body.optimization_id)
    optimizer, _ = load_optimizer(session, optimization)
    batches = body.batches or optimization.request["confirmation_batches"]
    settings = body.settings or optimization.result["solution"]["settings"]
    point, combination = optimizer.locate(settings)
    # Keep the settings as given; coding and decoding them could change the last digits.
    planned = optimizer.describe(point, combination, batches) | {"settings": settings}
    return Confirmation(
        optimization_id=optimization.id,
        design_id=optimization.design_id,
        notes=body.notes,
        batches=batches,
        planned=planned,
    )


@router.get("")
def list_confirmations(
    design_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[ConfirmationSummary]:
    design = get_by_public_id(session, Design, design_id)
    query = select(Confirmation).where(Confirmation.design_id == design.id)
    rows = session.scalars(query.order_by(Confirmation.id).limit(limit).offset(offset)).all()
    return [
        ConfirmationSummary(**_summary_fields(row), status=_evaluate(session, row)["status"])
        for row in rows
    ]


@router.get("/{confirmation_id}")
def get_confirmation(confirmation_id: str, session: SessionDep) -> ConfirmationRead:
    return confirmation_read(session, get_by_public_id(session, Confirmation, confirmation_id))


@router.post("/{confirmation_id}/mixes", status_code=201)
def add_mixes(
    confirmation_id: str, body: ConfirmationMixImport, session: SessionDep
) -> ConfirmationRead:
    """Record the actual proportions of confirmation batches: all rows or none."""
    row = get_by_public_id(session, Confirmation, confirmation_id)
    session.add_all(build_mixes(row, body, session))
    return _save(session, row, "數據同時被其他匯入寫入，請重試。")


def build_mixes(
    row: Confirmation, body: ConfirmationMixImport, session: SessionDep
) -> list[ConfirmationMix]:
    """Check proportions without storing them."""
    optimizer, _ = load_optimizer(session, session.get(Optimization, row.optimization_id))
    existing = latest(row.mixes, "batch")
    rows = []
    if len({item.batch for item in body.rows}) < len(body.rows):
        raise DOEError("DOE_INVALID_INPUT", "同一拌次重複出現。")
    for item in body.rows:
        check_factors(item.actual, optimizer.coding, item.batch, optimizer.blend)
        previous = existing.get((item.batch,))
        if previous is not None and body.reason is None:
            raise DOEError(
                "DOE_CONFLICT", "此拌次已登錄實際配比，更正時請填寫原因。", batch=item.batch
            )
        rows.append(
            ConfirmationMix(
                confirmation_id=row.id,
                batch=item.batch,
                actual=item.actual,
                version=previous.version + 1 if previous else 1,
                correction_reason=body.reason if previous else None,
            )
        )
    return rows


@router.post("/{confirmation_id}/values", status_code=201)
def add_values(
    confirmation_id: str, body: ConfirmationValueImport, session: SessionDep
) -> ConfirmationRead:
    """Store measured values of one response: all rows or none."""
    row = get_by_public_id(session, Confirmation, confirmation_id)
    session.add_all(build_values(row, body, session))
    return _save(session, row, "數據同時被其他匯入寫入，請重試。")


def build_values(
    row: Confirmation, body: ConfirmationValueImport, session: SessionDep
) -> list[ConfirmationValue]:
    """Check measured values without storing them."""
    _, analyses = load_optimizer(session, session.get(Optimization, row.optimization_id))
    if body.analysis_id not in analyses:
        raise DOEError(
            "DOE_INVALID_INPUT", "此確認試驗不包含這項分析。", analysis_id=body.analysis_id
        )
    analysis_id = analyses[body.analysis_id].id
    rows = []
    seen = {(v.batch, v.specimen) for v in row.values if v.analysis_id == analysis_id}
    for item in body.rows:
        if (item.batch, item.specimen) in seen:
            raise DOEError(
                "DOE_CONFLICT", "此試體已有數據，未保存任何資料；需要修改時請使用更正功能。",
                batch=item.batch, specimen=item.specimen,
            )
        seen.add((item.batch, item.specimen))
        rows.append(
            ConfirmationValue(
                confirmation_id=row.id, analysis_id=analysis_id, **item.model_dump()
            )
        )
    return rows


@router.post("/values/{value_id}/corrections", status_code=201)
def correct_value(
    value_id: str, body: ResponseCorrection, session: SessionDep
) -> ConfirmationRead:
    """Add a corrected value. The original row stays unchanged."""
    original = get_by_public_id(session, ConfirmationValue, value_id)
    row = session.get(Confirmation, original.confirmation_id)
    session.add(
        ConfirmationValue(
            confirmation_id=original.confirmation_id,
            analysis_id=original.analysis_id,
            batch=original.batch,
            specimen=original.specimen,
            value=body.value,
            version=original.version + 1,
            correction_reason=body.reason,
        )
    )
    return _save(session, row, "此數據已被更正，請對最新版本進行更正。")
