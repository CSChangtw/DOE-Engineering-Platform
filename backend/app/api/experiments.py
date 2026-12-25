from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import contains_eager, selectinload

from app.api.deps import SessionDep
from app.api.ids import get_by_public_id, public_id
from app.doe_engine.errors import DOEError
from app.models import Design, DesignRun, Experiment
from app.schemas.experiment import ExperimentCreate, ExperimentRead

router = APIRouter(prefix="/experiments", tags=["experiments"])


def _read(experiment: Experiment) -> ExperimentRead:
    return ExperimentRead(
        experiment_id=public_id(Experiment, experiment.id),
        design_id=public_id(Design, experiment.run.design_id),
        run_order=experiment.run.run_order,
        date=experiment.date,
        notes=experiment.notes,
        batches=sorted(batch.label for batch in experiment.batches),
    )


@router.post("", status_code=201)
def create_experiment(body: ExperimentCreate, session: SessionDep) -> ExperimentRead:
    design = get_by_public_id(session, Design, body.design_id)
    run = session.scalar(
        select(DesignRun).where(
            DesignRun.design_id == design.id, DesignRun.run_order == body.run_order
        )
    )
    if run is None:
        raise DOEError("DOE_NOT_FOUND", "設計中沒有此試驗順序。", run_order=body.run_order)
    experiment = Experiment(run=run, date=body.date, notes=body.notes)
    session.add(experiment)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError(
            "DOE_CONFLICT", "此試驗組合已有試驗紀錄。", run_order=body.run_order
        ) from exc
    return _read(experiment)


@router.get("")
def list_experiments(design_id: str, session: SessionDep) -> list[ExperimentRead]:
    design = get_by_public_id(session, Design, design_id)
    query = (
        select(Experiment)
        .join(Experiment.run)
        .where(DesignRun.design_id == design.id)
        .order_by(DesignRun.run_order)
        .options(contains_eager(Experiment.run), selectinload(Experiment.batches))
    )
    return [_read(experiment) for experiment in session.scalars(query)]
