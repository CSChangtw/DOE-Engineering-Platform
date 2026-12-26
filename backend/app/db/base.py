from datetime import UTC, datetime

from sqlalchemy import event
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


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
