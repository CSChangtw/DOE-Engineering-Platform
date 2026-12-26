import os
from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.orm import Session

import app.db.audit  # noqa: F401  (registers the models and the audit listeners)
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
    """Create missing tables and optional columns. Existing data is left untouched."""
    Base.metadata.create_all(bind)
    inspector = inspect(bind)
    with bind.begin() as connection:
        quote = bind.dialect.identifier_preparer.quote
        for table in Base.metadata.sorted_tables:
            existing = {column["name"] for column in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                if not column.nullable:
                    raise RuntimeError(f"{table.name}.{column.name} needs a real migration.")
                ddl = f"ALTER TABLE {quote(table.name)} ADD COLUMN {quote(column.name)} "
                ddl += column.type.compile(bind.dialect)
                for key in column.foreign_keys:
                    ddl += f" REFERENCES {quote(key.column.table.name)} ({quote(key.column.name)})"
                connection.execute(text(ddl))


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session
