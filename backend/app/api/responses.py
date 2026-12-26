from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import Offset, SessionDep
from app.api.ids import get_by_public_id, public_id
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import Batch, Design, DesignRun, Experiment, ResponseValue, Specimen
from app.schemas.experiment import (
    ImportResult,
    ResponseCorrection,
    ResponseImport,
    ResponseRead,
)
from app.services.responses import ResponseContext, fetch, responses_query

router = APIRouter(prefix="/responses", tags=["responses"])


def _read(row: ResponseContext) -> ResponseRead:
    return ResponseRead(
        response_id=public_id(ResponseValue, row.response.id),
        run_order=row.run.run_order,
        batch=row.batch.label,
        specimen=row.specimen.label,
        response=row.response.name,
        age_days=row.response.age_days,
        unit=row.response.unit,
        value=row.response.value,
        version=row.response.version,
        correction_reason=row.response.correction_reason,
        created_at=as_utc(row.response.created_at),
        created_by=row.response.author,
    )


@router.post("/import", status_code=201)
def import_responses(body: ResponseImport, session: SessionDep) -> ImportResult:
    """Store all rows or none. Missing experiments, batches and specimens are created."""
    design = get_by_public_id(session, Design, body.design_id)
    runs = {
        run.run_order: run
        for run in session.scalars(select(DesignRun).where(DesignRun.design_id == design.id))
    }
    unknown = sorted({row.run_order for row in body.rows} - set(runs))
    if unknown:
        raise DOEError("DOE_INVALID_INPUT", "設計中沒有這些試驗順序。", run_orders=unknown)

    same_response = fetch(
        session,
        responses_query(design, include_superseded=True).where(ResponseValue.name == body.response),
    )
    units = {row.response.unit for row in same_response} - {body.unit}
    if units:
        raise DOEError(
            "DOE_INVALID_INPUT",
            "單位與此反應值既有的數據不一致。",
            unit=body.unit,
            existing_unit=units.pop(),
        )
    seen = {
        (row.run.run_order, row.batch.label, row.specimen.label)
        for row in same_response
        if row.response.age_days == body.age_days
    }
    duplicates = []
    for row in body.rows:
        key = (row.run_order, row.batch, row.specimen)
        if key in seen:
            duplicates.append({"run_order": key[0], "batch": key[1], "specimen": key[2]})
        seen.add(key)
    if duplicates:
        raise DOEError(
            "DOE_CONFLICT",
            "這些試體已有相同反應值與齡期的數據，未匯入任何資料；需要更正時請使用更正功能。",
            duplicates=duplicates[:20],
            count=len(duplicates),
        )

    experiments = {
        experiment.run_id: experiment
        for experiment in session.scalars(
            select(Experiment)
            .join(Experiment.run)
            .where(DesignRun.design_id == design.id)
            .options(selectinload(Experiment.batches).selectinload(Batch.specimens))
        )
    }
    batches = {(e.run_id, b.label): b for e in experiments.values() for b in e.batches}
    specimens = {(*key, s.label): s for key, b in batches.items() for s in b.specimens}
    old_batches, old_specimens = len(batches), len(specimens)
    for row in body.rows:
        run = runs[row.run_order]
        batch_key = (run.id, row.batch)
        specimen_key = (*batch_key, row.specimen)
        if run.id not in experiments:
            experiments[run.id] = Experiment(run=run)
        if batch_key not in batches:
            batches[batch_key] = Batch(experiment=experiments[run.id], label=row.batch)
        if specimen_key not in specimens:
            specimens[specimen_key] = Specimen(batch=batches[batch_key], label=row.specimen)
        session.add(
            ResponseValue(
                specimen=specimens[specimen_key],
                name=body.response,
                age_days=body.age_days,
                unit=body.unit,
                value=row.value,
            )
        )
    try:
        session.commit()
    except IntegrityError as exc:  # another import stored the same specimens meanwhile
        session.rollback()
        raise DOEError("DOE_CONFLICT", "數據同時被其他匯入寫入，請重試。") from exc
    return ImportResult(
        design_id=body.design_id,
        imported=len(body.rows),
        new_batches=len(batches) - old_batches,
        new_specimens=len(specimens) - old_specimens,
        runs_without_data=sorted(set(runs) - {key[0] for key in seen}),
    )


@router.get("")
def list_responses(
    design_id: str,
    session: SessionDep,
    response: str | None = None,
    age_days: float | None = None,
    include_superseded: bool = False,
    limit: Annotated[int, Query(ge=1, le=10_000)] = 1000,
    offset: Offset = 0,
) -> list[ResponseRead]:
    design = get_by_public_id(session, Design, design_id)
    query = responses_query(design, include_superseded=include_superseded)
    if response is not None:
        query = query.where(ResponseValue.name == response)
    if age_days is not None:
        query = query.where(ResponseValue.age_days == age_days)
    return [_read(row) for row in fetch(session, query.limit(limit).offset(offset))]


@router.post("/{response_id}/corrections", status_code=201)
def correct_response(
    response_id: str, body: ResponseCorrection, session: SessionDep
) -> ResponseRead:
    """Add a corrected value. The original row stays unchanged."""
    original = get_by_public_id(session, ResponseValue, response_id)
    corrected = ResponseValue(
        specimen=original.specimen,
        name=original.name,
        age_days=original.age_days,
        unit=original.unit,
        value=body.value,
        version=original.version + 1,
        correction_reason=body.reason,
    )
    session.add(corrected)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError(
            "DOE_CONFLICT", "此數據已被更正，請對最新版本進行更正。", response_id=response_id
        ) from exc
    batch = corrected.specimen.batch
    return _read(ResponseContext(corrected, batch.experiment.run, batch, corrected.specimen))
