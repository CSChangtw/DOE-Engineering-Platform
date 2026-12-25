"""Queries over the append-only response table."""

from dataclasses import dataclass

from sqlalchemy import Select, select
from sqlalchemy.orm import Session, aliased

from app.models import Batch, Design, DesignRun, Experiment, ResponseValue, Specimen


@dataclass
class ResponseContext:
    """A response with its place in the run / batch / specimen hierarchy."""

    response: ResponseValue
    run: DesignRun
    batch: Batch
    specimen: Specimen


def responses_query(design: Design, *, include_superseded: bool = False) -> Select:
    query = (
        select(ResponseValue, DesignRun, Batch, Specimen)
        .join(Specimen, ResponseValue.specimen_id == Specimen.id)
        .join(Batch, Specimen.batch_id == Batch.id)
        .join(Experiment, Batch.experiment_id == Experiment.id)
        .join(DesignRun, Experiment.run_id == DesignRun.id)
        .where(DesignRun.design_id == design.id)
        .order_by(DesignRun.run_order, Batch.id, Specimen.id, ResponseValue.id)
    )
    if not include_superseded:
        newer = aliased(ResponseValue)
        query = query.where(
            ~select(newer.id)
            .where(
                newer.specimen_id == ResponseValue.specimen_id,
                newer.name == ResponseValue.name,
                newer.age_days == ResponseValue.age_days,
                newer.version > ResponseValue.version,
            )
            .exists()
        )
    return query


def fetch(session: Session, query: Select) -> list[ResponseContext]:
    return [ResponseContext(*row) for row in session.execute(query)]
