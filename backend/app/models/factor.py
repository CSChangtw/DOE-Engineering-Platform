from sqlalchemy import JSON, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Factor(Base):
    __tablename__ = "factors"
    __table_args__ = (UniqueConstraint("project_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(20))
    unit: Mapped[str | None] = mapped_column(String(40))
    low: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)
    limit_min: Mapped[float | None] = mapped_column(Float)
    limit_max: Mapped[float | None] = mapped_column(Float)
    level_rows: Mapped[list["FactorLevel"]] = relationship(
        order_by="FactorLevel.position", lazy="selectin", cascade="all, delete-orphan"
    )

    @property
    def levels(self) -> list[float | str] | None:
        return [row.value for row in self.level_rows] or None


class FactorLevel(Base):
    __tablename__ = "factor_levels"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    factor_id: Mapped[int] = mapped_column(ForeignKey("factors.id"), index=True)
    position: Mapped[int]
    # Number for a continuous factor, text for a categorical one.
    value: Mapped[float | str] = mapped_column(JSON)
