from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.api.ids import get_by_public_id, public_id
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import Batch, BatchMix, Design, DesignRun, Experiment
from app.schemas.mix import MixImport, MixImportResult, MixRead
from app.services.mixes import (
    check_factors,
    continuous_coding,
    current_mixes,
    design_mixes,
    deviation_warnings,
    mixture_total,
)

router = APIRouter(prefix="/mixes", tags=["mixes"])


@router.post("/import", status_code=201)
def import_mixes(body: MixImport, session: SessionDep) -> MixImportResult:
    """Record actual proportions by batch: all rows or none."""
    design = get_by_public_id(session, Design, body.design_id)
    runs = {run.run_order: run for run in design.runs}
    coding = continuous_coding(design)
    if not coding:
        raise DOEError("DOE_INVALID_INPUT", "設計沒有連續因子，不需要登錄實際配比。")
    experiments = {
        experiment.run_id: experiment
        for experiment in session.scalars(
            select(Experiment)
            .join(Experiment.run)
            .where(DesignRun.design_id == design.id)
            .options(selectinload(Experiment.batches))
        )
    }
    batches = {(e.run_id, b.label): b for e in experiments.values() for b in e.batches}
    existing = current_mixes(session, design)

    seen, warnings = set(), []
    for row in body.rows:
        run = runs.get(row.run_order)
        if run is None:
            raise DOEError(
                "DOE_INVALID_INPUT", "設計中沒有這些試驗順序。", run_orders=[row.run_order]
            )
        where = f"試驗 {row.run_order}／拌次 {row.batch} "
        check_factors(row.actual, coding, where.strip(), mixture_total(design))
        key = (run.id, row.batch)
        if key in seen:
            raise DOEError("DOE_INVALID_INPUT", "同一拌次重複出現。", batch=where.strip())
        seen.add(key)
        warnings += deviation_warnings(where, row.actual, run.actual, coding)
        if run.id not in experiments:
            experiments[run.id] = Experiment(run=run)
        if key not in batches:
            batches[key] = Batch(experiment=experiments[run.id], label=row.batch)
        previous = existing.get(batches[key].id)
        if previous is not None and body.reason is None:
            raise DOEError(
                "DOE_CONFLICT", "此拌次已登錄實際配比，更正時請填寫原因。", batch=where.strip()
            )
        session.add(
            BatchMix(
                batch=batches[key],
                actual=row.actual,
                version=previous.version + 1 if previous else 1,
                correction_reason=body.reason if previous else None,
            )
        )
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError("DOE_CONFLICT", "數據同時被其他匯入寫入，請重試。") from exc
    return MixImportResult(imported=len(body.rows), warnings=warnings)


@router.get("")
def list_mixes(
    design_id: str, session: SessionDep, include_superseded: bool = False
) -> list[MixRead]:
    design = get_by_public_id(session, Design, design_id)
    latest = {mix.id for mix in current_mixes(session, design).values()}
    return [
        MixRead(
            mix_id=public_id(BatchMix, mix.id),
            run_order=run.run_order,
            batch=batch.label,
            actual=mix.actual,
            version=mix.version,
            correction_reason=mix.correction_reason,
            created_at=as_utc(mix.created_at),
            created_by=mix.author,
        )
        for mix, batch, run in design_mixes(session, design)
        if include_superseded or mix.id in latest
    ]
