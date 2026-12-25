import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.db.base import Base
from app.db.session import get_session, init_db, make_engine
from app.main import app


@pytest.fixture
def engine(tmp_path):
    """A fresh SQLite file, or TEST_DATABASE_URL, whose tables are DROPPED before each test."""
    engine = make_engine(os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.drop_all(engine)
    init_db(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine):
    def session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session
    yield TestClient(app, base_url="http://test/api/v1/", raise_server_exceptions=False)
    app.dependency_overrides.clear()


@pytest.fixture
def project(client):
    return client.post("projects", json={"name": "爐石粉混凝土"}).json()["project_id"]
