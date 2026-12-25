import os

from sqlalchemy import create_engine

import app.models.project  # noqa: F401  (registers the table on Base.metadata)
from app.db.base import Base

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./doe_platform.db")

engine = create_engine(DATABASE_URL)


def init_db(bind=engine) -> None:
    """Create missing tables. Existing tables and data are left untouched."""
    Base.metadata.create_all(bind)
