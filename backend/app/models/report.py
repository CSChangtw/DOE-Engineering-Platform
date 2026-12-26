from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, LargeBinary, String, UniqueConstraint
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app.db.base import Base, CreatedBy, append_only, utc_now


class Report(CreatedBy, Base):
    """An issued report. It is never updated: later data needs a new report."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    design_id: Mapped[int] = mapped_column(ForeignKey("designs.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    title: Mapped[str] = mapped_column(String(200))
    # Which records it covers.
    contents: Mapped[dict[str, Any]] = mapped_column(JSON)
    files: Mapped[list["ReportFile"]] = relationship(order_by="ReportFile.id")


class ReportFile(Base):
    """Kept in the database, so that a database backup includes the reports."""

    __tablename__ = "report_files"
    __table_args__ = (UniqueConstraint("report_id", "format"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id"))
    format: Mapped[str] = mapped_column(String(10))
    size: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    content: Mapped[bytes] = deferred(mapped_column(LargeBinary))


append_only(Report, ReportFile)
