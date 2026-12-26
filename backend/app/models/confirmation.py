"""Confirmation test of an optimized mix: plan -> batches -> specimens -> measured values.

Kept apart from the design's own data, so it never enters the regression it is checking.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedBy, append_only, utc_now


class Confirmation(CreatedBy, Base):
    """The plan, with predictions frozen before any result is entered."""

    __tablename__ = "confirmations"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    optimization_id: Mapped[int] = mapped_column(ForeignKey("optimization_results.id"))
    design_id: Mapped[int] = mapped_column(ForeignKey("designs.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    notes: Mapped[str | None] = mapped_column(Text)
    batches: Mapped[int]
    planned: Mapped[dict[str, Any]] = mapped_column(JSON)
    mixes: Mapped[list["ConfirmationMix"]] = relationship(order_by="ConfirmationMix.id")
    values: Mapped[list["ConfirmationValue"]] = relationship(order_by="ConfirmationValue.id")


class ConfirmationMix(CreatedBy, Base):
    """Actual proportions of one confirmation batch."""

    __tablename__ = "confirmation_mixes"
    __table_args__ = (UniqueConstraint("confirmation_id", "batch", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    confirmation_id: Mapped[int] = mapped_column(ForeignKey("confirmations.id"))
    batch: Mapped[str] = mapped_column(String(40))
    actual: Mapped[dict[str, float]] = mapped_column(JSON)
    version: Mapped[int] = mapped_column(default=1)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class ConfirmationValue(CreatedBy, Base):
    """One measured value; name, age and unit are those of the analysis."""

    __tablename__ = "confirmation_values"
    __table_args__ = (
        UniqueConstraint("confirmation_id", "analysis_id", "batch", "specimen", "version"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    confirmation_id: Mapped[int] = mapped_column(ForeignKey("confirmations.id"))
    analysis_id: Mapped[int] = mapped_column(ForeignKey("analyses.id"))
    batch: Mapped[str] = mapped_column(String(40))
    specimen: Mapped[str] = mapped_column(String(40))
    value: Mapped[float]
    version: Mapped[int] = mapped_column(default=1)
    correction_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


append_only(Confirmation, ConfirmationMix, ConfirmationValue)
