from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedBy, utc_now


class Design(CreatedBy, Base):
    """A generated design. It is never updated: a change means a new design."""

    __tablename__ = "designs"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    method_id: Mapped[str] = mapped_column(String(10))
    engine_version: Mapped[str] = mapped_column(String(20))
    design_size: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    # Copy of the factors as used, so later project changes do not alter the record.
    factors: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    options: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Copy of the limits on factor combinations; null for designs made before they existed.
    constraints: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    # Engine metadata: random seed, diagnostics, warnings.
    details: Mapped[dict[str, Any]] = mapped_column(JSON)
    runs: Mapped[list["DesignRun"]] = relationship(order_by="DesignRun.run_order")


class DesignRun(Base):
    __tablename__ = "design_runs"
    __table_args__ = (UniqueConstraint("design_id", "run_order"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    design_id: Mapped[int] = mapped_column(ForeignKey("designs.id"))
    run_order: Mapped[int]
    std_order: Mapped[int]
    replicate: Mapped[int]
    block: Mapped[int | None]
    point_type: Mapped[str] = mapped_column(String(20))
    coded: Mapped[dict[str, float]] = mapped_column(JSON)
    actual: Mapped[dict[str, Any]] = mapped_column(JSON)
