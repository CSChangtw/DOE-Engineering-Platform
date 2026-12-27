"""Daily verified backups of the SQLite database, and restoring them.

python -m app.backup run              back up every day at BACKUP_TIME, until stopped
python -m app.backup create           back up now
python -m app.backup list
python -m app.backup check            exit with an error unless a recent backup exists
python -m app.backup restore <file>   replace the database; stop the server first
"""

import argparse
import gzip
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import sys
import time
from contextlib import closing, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import make_url

NAME = re.compile(r"doe-(\d{8}T\d{6}Z)(-before-restore)?\.db\.gz")
STATUS = "status.json"
MAX_AGE = timedelta(hours=26)  # a day, and time for a retry
RETRY = timedelta(minutes=10)


class BackupError(Exception):
    pass


def backup_dir() -> Path | None:
    """Where backups are kept, or None if this installation makes none."""
    path = os.getenv("BACKUP_DIR")
    return Path(path) if path else None


def _directory() -> Path:
    directory = backup_dir()
    if directory is None:
        raise BackupError("請設定 BACKUP_DIR（備份資料夾）。")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _database() -> Path:
    url = make_url(os.getenv("DATABASE_URL", "sqlite:///./doe_platform.db"))
    if url.get_backend_name() != "sqlite" or not url.database:
        raise BackupError("此工具只備份 SQLite；PostgreSQL 請使用 pg_dump。")
    return Path(url.database)


def _taken_at(path: Path) -> datetime:
    return datetime.strptime(NAME.fullmatch(path.name)[1], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


def list_backups(directory: Path) -> list[Path]:
    """Newest first."""
    return sorted((p for p in directory.iterdir() if NAME.fullmatch(p.name)), reverse=True)


def _check(path: Path) -> None:
    """Raise unless the file is an intact database of this application."""
    try:
        with closing(sqlite3.connect(path)) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
            connection.execute("SELECT count(*) FROM projects").fetchone()
    except sqlite3.Error as exc:
        raise BackupError(f"資料庫檢查失敗：{exc}") from exc
    if result != "ok":
        raise BackupError(f"資料庫檢查失敗：{result}")


def _unpack(archive: Path, target: Path) -> None:
    try:
        with gzip.open(archive, "rb") as source, target.open("wb") as output:
            shutil.copyfileobj(source, output)
    except (OSError, EOFError) as exc:
        raise BackupError(f"無法讀取備份檔：{exc}") from exc
    _check(target)


def _sync(path: Path) -> None:
    with path.open("rb+") as file:
        os.fsync(file.fileno())


def create(now: datetime | None = None, suffix: str = "") -> Path:
    """Copy the database while it is in use, then prove that the copy can be read back."""
    database, directory = _database(), _directory()
    if not database.is_file():
        raise BackupError("還沒有資料庫可以備份。")
    now = now or datetime.now(UTC)
    final = directory / f"doe-{now:%Y%m%dT%H%M%SZ}{suffix}.db.gz"
    # Names of its own, because a manual backup can run at the same time as the daily one.
    token = secrets.token_hex(4)
    copy, packed, unpacked = (
        directory / f".partial-{token}-{kind}" for kind in ("db", "gz", "check")
    )
    try:
        for leftover in directory.glob(".partial-*-*"):  # of a backup that was cut off
            with suppress(FileNotFoundError):  # another backup may just have finished
                if leftover.stat().st_mtime < time.time() - 86400:
                    leftover.unlink()
        for path in (copy, packed, unpacked):
            path.touch(mode=0o600)  # backups hold everything, including password hashes
        with (
            closing(sqlite3.connect(database, timeout=30)) as source,
            closing(sqlite3.connect(copy)) as target,
        ):
            source.backup(target)
        with copy.open("rb") as source, gzip.open(packed, "wb", compresslevel=6) as output:
            shutil.copyfileobj(source, output)
        _unpack(packed, unpacked)
        _sync(packed)
        packed.replace(final)
    except (OSError, sqlite3.Error) as exc:
        raise BackupError(f"備份失敗：{exc}") from exc
    finally:
        for leftover in (copy, packed, unpacked):
            leftover.unlink(missing_ok=True)
    return final


def prune(directory: Path, keep_days: int, keep_months: int) -> list[Path]:
    """Keep every recent backup and the last one of each earlier month."""
    backups = list_backups(directory)
    if not backups:
        return []
    newest = _taken_at(backups[0])
    months: list[str] = []
    removed = []
    for path in backups:
        taken = _taken_at(path)
        month = f"{taken:%Y%m}"
        last_of_month = month not in months
        if last_of_month:
            months.append(month)
        if taken >= newest - timedelta(days=keep_days):
            continue
        if last_of_month and len(months) <= keep_months:
            continue
        path.unlink()
        removed.append(path)
    return removed


def _write_status(directory: Path, error: str | None) -> None:
    status = {"error": error, "at": datetime.now(UTC).isoformat()}
    temporary = directory / ".partial-status"
    temporary.write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    temporary.replace(directory / STATUS)


def status(directory: Path, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    if not directory.is_dir():
        return {"count": 0, "last": None, "size": None, "error": None, "healthy": False}
    backups = [path for path in list_backups(directory) if not NAME.fullmatch(path.name)[2]]
    try:
        error = json.loads((directory / STATUS).read_text(encoding="utf-8"))["error"]
    except (OSError, ValueError, KeyError):
        error = None
    last = _taken_at(backups[0]) if backups else None
    return {
        "count": len(backups),
        "last": last,
        "size": backups[0].stat().st_size if backups else None,
        "error": error,
        "healthy": error is None and last is not None and now - last <= MAX_AGE,
    }


def back_up_and_prune() -> Path:
    directory = _directory()
    try:
        path = create()
        prune(
            directory,
            int(os.getenv("BACKUP_KEEP_DAYS", "30")),
            int(os.getenv("BACKUP_KEEP_MONTHS", "12")),
        )
    except Exception as exc:
        _write_status(directory, str(exc))
        raise
    _write_status(directory, None)
    return path


def next_run(now: datetime, at: str, zone: ZoneInfo) -> datetime:
    """The next time the clock in `zone` shows `at`."""
    hour, minute = (int(part) for part in at.split(":"))
    local = now.astimezone(zone)
    planned = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if planned <= local:
        planned += timedelta(days=1)
    return planned.astimezone(UTC)


def run_forever() -> None:
    at = os.getenv("BACKUP_TIME", "02:30")
    zone = ZoneInfo(os.getenv("REPORT_TIMEZONE", "Asia/Taipei"))
    due = next_run(datetime.now(UTC), at, zone)  # also rejects a mistyped time at once
    if not status(_directory())["healthy"]:
        due = datetime.now(UTC)
    while True:
        # Short sleeps, so that the schedule survives the computer being suspended.
        while datetime.now(UTC) < due:
            time.sleep(min(60, max(1, (due - datetime.now(UTC)).total_seconds())))
        try:
            print(f"已備份並檢查：{back_up_and_prune().name}", flush=True)
            due = next_run(datetime.now(UTC), at, zone)
        except (BackupError, OSError) as exc:  # keep trying: a full disk may be cleared
            print(f"備份失敗，十分鐘後重試：{exc}", file=sys.stderr, flush=True)
            due = datetime.now(UTC) + RETRY


def _server_running() -> bool:
    """Whether the API answers here or, inside Docker Compose, in its container."""
    for host in ("127.0.0.1", "backend"):
        try:
            socket.create_connection((host, 8000), timeout=2).close()
            return True
        except OSError:
            continue
    return False


def restore(name: str) -> tuple[Path, Path | None]:
    """Replace the database by a backup. The current one is backed up first if it is readable."""
    database, directory = _database(), _directory()
    archive = directory / name
    if Path(name).name != name or not NAME.fullmatch(name) or not archive.is_file():
        raise BackupError("備份資料夾中沒有這個備份檔，請用 list 查看。")
    incoming = database.with_name(f"{database.name}.restoring")
    incoming.unlink(missing_ok=True)
    try:
        incoming.touch(mode=0o600)
        _unpack(archive, incoming)
        with closing(sqlite3.connect(incoming)) as connection, connection:
            # Sign-ins revoked since the backup must not come back to life.
            if connection.execute(
                "SELECT 1 FROM sqlite_master WHERE name = 'auth_tokens'"
            ).fetchone():
                connection.execute("DELETE FROM auth_tokens")
        saved = None
        if database.is_file():
            try:
                saved = create(suffix="-before-restore")
            except BackupError:
                # Too damaged for a verified backup: keep the file itself.
                saved = database.with_name(f"{database.name}.damaged-{int(time.time())}")
                shutil.copy2(database, saved)
        for journal in ("-journal", "-wal", "-shm"):
            database.with_name(database.name + journal).unlink(missing_ok=True)
        _sync(incoming)
        incoming.replace(database)
    finally:
        incoming.unlink(missing_ok=True)
    return archive, saved


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.backup")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "create", "list", "check"):
        commands.add_parser(name)
    command = commands.add_parser("restore")
    command.add_argument("file")
    command.add_argument("--yes", action="store_true", help="不再詢問")
    arguments = parser.parse_args()
    try:
        match arguments.command:
            case "run":
                run_forever()
            case "create":
                print(f"已備份並檢查：{back_up_and_prune().name}")
            case "list":
                for path in list_backups(_directory()):
                    print(f"{path.name}  {path.stat().st_size / 1024:.0f} KB")
            case "check":
                if not (state := status(_directory()))["healthy"]:
                    raise BackupError(state["error"] or "沒有最近一天的備份。")
            case "restore":
                if _server_running():
                    # It would go on writing to the replaced file, and lose that data.
                    raise BackupError("後端服務仍在執行，請先停止再還原。")
                print("還原會取代目前的資料庫。")
                if not arguments.yes and input("確定要還原請輸入 yes：").strip() != "yes":
                    raise BackupError("已取消。")
                archive, saved = restore(arguments.file)
                print(f"已還原 {archive.name}。")
                if saved:
                    print(f"還原前的資料庫保存為 {saved.name}。")
    except (BackupError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
