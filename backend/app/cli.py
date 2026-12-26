"""Account commands for whoever runs the server.

python -m app.cli create-admin
python -m app.cli reset-password
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import engine, init_db
from app.doe_engine.errors import DOEError
from app.models import User
from app.services.accounts import (
    check_new_password,
    hash_password,
    normalize_username,
    revoke_tokens,
)


def _password() -> str:
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\n")
    password = getpass.getpass("密碼（輸入時不會顯示）：")
    if getpass.getpass("再輸入一次：") != password:
        raise DOEError("DOE_INVALID_INPUT", "兩次輸入的密碼不同。")
    return password


def _ask(prompt: str) -> str:
    if sys.stdin.isatty():
        return input(prompt).strip()
    return sys.stdin.readline().strip()


def run(command: str, bind=engine) -> str:
    init_db(bind)
    with Session(bind) as session:
        username = normalize_username(_ask("帳號："))
        user = session.scalar(select(User).where(User.username == username))
        if command == "create-admin":
            if user is not None:
                raise DOEError("DOE_CONFLICT", "此帳號已存在。")
            display_name = _ask("顯示名稱：") or username
            password = _password()
            check_new_password(password, username)
            session.add(
                User(
                    username=username,
                    display_name=display_name[:100],
                    password_hash=hash_password(password),
                    role="admin",
                )
            )
            message = f"已建立管理員「{username}」。"
        else:
            if user is None:
                raise DOEError("DOE_NOT_FOUND", "沒有此帳號。")
            password = _password()
            check_new_password(password, username)
            user.password_hash = hash_password(password)
            user.must_change_password = False
            user.active = True
            revoke_tokens(session, user.id)
            message = f"已重設「{username}」的密碼並啟用帳號。"
        session.commit()
    return message


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    parser.add_argument("command", choices=["create-admin", "reset-password"])
    try:
        print(run(parser.parse_args().command))
    except DOEError as exc:
        print(exc.message, file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\n已取消。", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
