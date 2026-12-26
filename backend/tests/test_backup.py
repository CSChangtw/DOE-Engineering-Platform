import gzip
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.orm import Session

from app import backup
from app.db.session import init_db, make_engine
from app.models import AuthToken, Project, User
from app.services import accounts
from tests.helpers import fails, ok

NOW = datetime(2026, 12, 26, 1, 0, tzinfo=UTC)


@pytest.fixture
def database(tmp_path, monkeypatch):
    """A database in use, with one project and a signed-in user."""
    path = tmp_path / "data" / "doe.db"
    path.parent.mkdir()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "backups"))
    engine = make_engine(f"sqlite:///{path}")
    init_db(engine)
    with Session(engine) as session:
        user = User(username="a1", display_name="甲", password_hash="x")
        session.add_all([user, Project(name="備份時的專案")])
        session.flush()
        accounts.issue_token(session, user)
        session.commit()
    yield path
    engine.dispose()


def projects(path):
    with sqlite3.connect(path) as connection:
        return [row[0] for row in connection.execute("SELECT name FROM projects ORDER BY id")]


def command(monkeypatch, *arguments):
    monkeypatch.setattr(sys, "argv", ["backup", *arguments])
    return backup.main()


def test_backup_and_restore(database, tmp_path):
    path = backup.back_up_and_prune()
    assert path.stat().st_mode & 0o077 == 0
    assert [p.name for p in path.parent.iterdir() if p.name.startswith(".")] == []
    assert backup.status(path.parent)["healthy"]
    with sqlite3.connect(database) as connection:
        connection.execute("UPDATE projects SET name = '後來改壞的'")
    _, saved = backup.restore(path.name)
    assert projects(database) == ["備份時的專案"]
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT count(*) FROM auth_tokens").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM users").fetchone() == (1,)
    # The state before the restore is kept, and can be restored in turn.
    backup.restore(saved.name)
    assert projects(database) == ["後來改壞的"]


def test_backup_during_a_write(database):
    """An unfinished transaction is not part of the backup."""
    writer = sqlite3.connect(database)
    writer.execute("INSERT INTO projects (name, domain) VALUES ('未完成', 'x')")
    path = backup.create()
    writer.commit()
    writer.close()
    unpacked = database.with_name("check.db")
    unpacked.write_bytes(gzip.decompress(path.read_bytes()))
    assert projects(unpacked) == ["備份時的專案"]


@pytest.mark.parametrize("damage", [lambda b: b[: len(b) // 2], lambda b: b"not a backup"])
def test_damaged_backups_do_not_replace_the_database(database, damage):
    path = backup.create()
    path.write_bytes(damage(path.read_bytes()))
    with pytest.raises(backup.BackupError):
        backup.restore(path.name)
    assert projects(database) == ["備份時的專案"]
    assert list(database.parent.iterdir()) == [database]


def test_damaged_database_is_kept_when_restoring(database):
    path = backup.create()
    database.write_bytes(b"broken" * 1000)
    _, saved = backup.restore(path.name)
    assert projects(database) == ["備份時的專案"]
    assert saved.read_bytes() == b"broken" * 1000


def test_restore_refuses_other_files(database, tmp_path):
    (tmp_path / "secret.db.gz").write_bytes(b"x")
    for name in ("../secret.db.gz", "doe-20260101T000000Z.db.gz", "status.json"):
        with pytest.raises(backup.BackupError):
            backup.restore(name)


def test_failures_are_recorded(database, monkeypatch, capsys):
    good = backup.back_up_and_prune()
    database.write_bytes(b"broken" * 1000)
    assert command(monkeypatch, "create") == 1
    state = backup.status(good.parent)
    assert state["error"] and not state["healthy"] and state["count"] == 1
    assert command(monkeypatch, "check") == 1
    assert good.is_file()


def test_status_expires(database):
    path = backup.create(NOW)
    assert backup.status(path.parent, NOW + timedelta(hours=25))["healthy"]
    assert not backup.status(path.parent, NOW + timedelta(hours=27))["healthy"]


def test_prune_keeps_recent_and_monthly(tmp_path):
    for days in range(500):
        name = f"doe-{NOW - timedelta(days=days):%Y%m%dT%H%M%SZ}.db.gz"
        (tmp_path / name).touch()
    (tmp_path / "my-own-copy.db.gz").touch()
    backup.prune(tmp_path, 30, 12)
    kept = [p.name[4:12] for p in backup.list_backups(tmp_path)]
    assert len(kept) == 31 + 10  # the last 30 days touch two of the twelve months
    assert kept[31:34] == ["20261031", "20260930", "20260831"] and kept[-1] == "20260131"
    assert (tmp_path / "my-own-copy.db.gz").exists()
    assert backup.prune(tmp_path, 30, 12) == []


def test_old_backups_survive_when_new_ones_stop(tmp_path):
    for days in range(400, 410):
        (tmp_path / f"doe-{NOW - timedelta(days=days):%Y%m%dT%H%M%SZ}.db.gz").touch()
    assert backup.prune(tmp_path, 30, 12) == []


def test_schedule():
    taipei = ZoneInfo("Asia/Taipei")
    assert backup.next_run(NOW, "02:30", taipei) == datetime(2026, 12, 26, 18, 30, tzinfo=UTC)
    assert backup.next_run(NOW, "09:30", taipei) == datetime(2026, 12, 26, 1, 30, tzinfo=UTC)
    with pytest.raises(ValueError):
        backup.next_run(NOW, "25:00", taipei)


def test_postgresql_is_refused(monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://x@y/z")
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    with pytest.raises(backup.BackupError, match="pg_dump"):
        backup.create()


def test_administrators_see_the_backup_status(client, tmp_path, monkeypatch):
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    assert ok(client.get("system/backup"))["configured"] is False
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path))
    (tmp_path / f"doe-{datetime.now(UTC):%Y%m%dT%H%M%SZ}.db.gz").write_bytes(b"12345")
    state = ok(client.get("system/backup"))
    assert (state["configured"], state["healthy"], state["count"], state["size"]) == (
        True, True, 1, 5,
    )


def test_guessing_across_accounts_is_throttled(client, engine):
    def attempt(name, password="wrong password"):
        return client.post("auth/token", json={"username": name, "password": password})

    for i in range(accounts.address_throttle.limit - 1):
        fails(attempt(f"name{i}"), 401, "DOE_AUTH_REQUIRED")
    # Signing in does not use up the allowance, nor give a guesser a new one.
    for _ in range(3):
        ok(attempt("admin", "correct horse 42"))
    fails(attempt("another"), 401, "DOE_AUTH_REQUIRED")
    fails(attempt("admin", "correct horse 42"), 429, "DOE_RATE_LIMITED")
    with Session(engine) as session:
        assert session.query(AuthToken).count() == 4


def test_restore_command_needs_the_server_stopped(database, monkeypatch, capsys):
    path = backup.create()
    monkeypatch.setattr(backup, "_server_running", lambda: True)
    assert command(monkeypatch, "restore", path.name, "--yes") == 1
    assert "仍在執行" in capsys.readouterr().err
    monkeypatch.setattr(backup, "_server_running", lambda: False)
    monkeypatch.setattr("builtins.input", lambda _: "no")
    assert command(monkeypatch, "restore", path.name) == 1
    assert command(monkeypatch, "restore", path.name, "--yes") == 0
    assert "已還原" in capsys.readouterr().out
