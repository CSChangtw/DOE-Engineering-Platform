from sqlalchemy import JSON, Float, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class FactorConstraint(Base):
    """A limit on a combination of a project's factors, which are named and not linked.

    Factors are changed by deleting and adding them again, and the limit has to survive that.
    """

    __tablename__ = "factor_constraints"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    terms: Mapped[dict[str, float]] = mapped_column(JSON)
    low: Mapped[float | None] = mapped_column(Float)
    high: Mapped[float | None] = mapped_column(Float)

    def as_dict(self) -> dict:
        return {"terms": self.terms, "low": self.low, "high": self.high}
