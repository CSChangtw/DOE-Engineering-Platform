import os
from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (registers the tables on Base.metadata)
from app.db.base import Base

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./doe_platform.db")


def make_engine(url: str) -> Engine:
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        # SQLite ignores foreign keys unless each connection asks for them.
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine


engine = make_engine(DATABASE_URL)


def init_db(bind=engine) -> None:
    """Create missing tables. Existing tables and data are left untouched."""
    Base.metadata.create_all(bind)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
