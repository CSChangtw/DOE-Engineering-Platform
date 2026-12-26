import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.agents import skills
from app.db.base import Base
from app.db.session import get_session, init_db, make_engine
from app.main import app
from app.models import User
from app.services import accounts

PASSWORD = "correct horse 42"


@pytest.fixture
def engine(tmp_path):
    """A fresh SQLite file, or TEST_DATABASE_URL, whose tables are DROPPED before each test."""
    engine = make_engine(os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}")
    Base.metadata.drop_all(engine)
    init_db(engine)
    skills.register(engine)
    yield engine
    engine.dispose()


@pytest.fixture
def anonymous(engine, monkeypatch):
    monkeypatch.setattr(accounts, "COST", (2, 1, 1))  # real hashing is slow on purpose
    monkeypatch.setattr(accounts, "throttle", accounts.Throttle())
    monkeypatch.setattr(accounts, "address_throttle", accounts.Throttle(limit=30))

    def session():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_session] = session
    yield TestClient(app, base_url="http://test/api/v1/", raise_server_exceptions=False)
    app.dependency_overrides.clear()


@pytest.fixture
def client(anonymous, engine):
    """Signed in as an administrator."""
    with Session(engine) as session:
        user = User(
            username="admin", display_name="管理員", role="admin",
            password_hash=accounts.hash_password(PASSWORD),
        )
        session.add(user)
        session.flush()
        token, _ = accounts.issue_token(session, user)
        session.commit()
    anonymous.headers["Authorization"] = f"Bearer {token}"
    return anonymous


@pytest.fixture
def project(client):
    return client.post("projects", json={"name": "爐石粉混凝土"}).json()["project_id"]
