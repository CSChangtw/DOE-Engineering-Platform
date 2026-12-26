from datetime import UTC, datetime

from sqlalchemy import ForeignKey, event
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class CreatedBy:
    """Records who created a row; filled in by app.db.audit. Null for older rows."""

    @declared_attr
    def created_by_id(cls) -> Mapped[int | None]:
        return mapped_column(ForeignKey("users.id"))

    @declared_attr
    def created_by(cls) -> Mapped["User | None"]:  # noqa: F821
        return relationship("User")

    @property
    def author(self) -> str | None:
        return self.created_by.display_name if self.created_by else None


def utc_now() -> datetime:
    return datetime.now(UTC)


def append_only(*models: type) -> None:
    """Refuse updates and deletes of measured data; corrections are new rows."""

    def forbid(*_):
        raise RuntimeError("Raw data is append-only; add a correction instead.")

    for model in models:
        event.listen(model, "before_update", forbid)
        event.listen(model, "before_delete", forbid)


def as_utc(value: datetime) -> datetime:
    """SQLite drops the time zone; every stored timestamp is UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)
