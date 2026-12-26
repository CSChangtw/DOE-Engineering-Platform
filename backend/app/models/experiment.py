"""Test data: design run -> experiment -> independent batch -> specimen -> response."""

import datetime as dt

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedBy, append_only, utc_now
from app.models.design import DesignRun


class Experiment(Base):
    """The physical execution of one design run."""

    __tablename__ = "experiments"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("design_runs.id"), unique=True)
    date: Mapped[dt.date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(Text)
    run: Mapped[DesignRun] = relationship()
    batches: Mapped[list["Batch"]] = relationship(back_populates="experiment")


class Batch(Base):
    """One independent mix: the experimental unit in every analysis."""

    __tablename__ = "batches"
    __table_args__ = (UniqueConstraint("experiment_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    experiment_id: Mapped[int] = mapped_column(ForeignKey("experiments.id"))
    label: Mapped[str] = mapped_column(String(40))
    experiment: Mapped[Experiment] = relationship(back_populates="batches")
    specimens: Mapped[list["Specimen"]] = relationship(back_populates="batch")


class Specimen(Base):
    __tablename__ = "specimens"
    __table_args__ = (UniqueConstraint("batch_id", "label"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    label: Mapped[str] = mapped_column(String(40))
    batch: Mapped[Batch] = relationship(back_populates="specimens")


class ResponseValue(CreatedBy, Base):
    """One measured value. Append-only: a correction is a new row with the next version."""

    __tablename__ = "responses"
    __table_args__ = (UniqueConstraint("specimen_id", "name", "age_days", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    specimen_id: Mapped[int] = mapped_column(ForeignKey("specimens.id"))
    name: Mapped[str] = mapped_column(String(100))
    age_days: Mapped[float] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(40))
    value: Mapped[float] = mapped_column(Float)
    version: Mapped[int] = mapped_column(default=1)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    specimen: Mapped[Specimen] = relationship()


class BatchMix(CreatedBy, Base):
    """Actual proportions of one batch. Append-only, like the measured values."""

    __tablename__ = "batch_mixes"
    __table_args__ = (UniqueConstraint("batch_id", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    batch_id: Mapped[int] = mapped_column(ForeignKey("batches.id"))
    actual: Mapped[dict[str, float]] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    batch: Mapped[Batch] = relationship()


append_only(ResponseValue, BatchMix)
