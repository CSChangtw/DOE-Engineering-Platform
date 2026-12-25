from datetime import UTC, datetime

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


def utc_now() -> datetime:
    return datetime.now(UTC)


def as_utc(value: datetime) -> datetime:
    """SQLite drops the time zone; every stored timestamp is UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)
