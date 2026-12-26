from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedBy, utc_now


class Analysis(CreatedBy, Base):
    """A finished analysis with the data it used. It is never updated."""

    __tablename__ = "analyses"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    design_id: Mapped[int] = mapped_column(ForeignKey("designs.id"), index=True)
    response: Mapped[str] = mapped_column(String(100))
    age_days: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    request: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Engine and package versions, input hash.
    trace: Mapped[dict[str, Any]] = mapped_column(JSON)
    # Batch-level observations with the specimen values and response IDs behind them.
    data: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
