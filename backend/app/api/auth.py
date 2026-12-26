import os

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from app.api.access import Actor
from app.api.deps import COOKIE, PublicSession, SignedInSession
from app.api.ids import public_id
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import AuditLog, AuthToken, User
from app.schemas.account import AuthStatus, Credentials, PasswordChange, TokenRead, UserRead
from app.services.accounts import (
    check_credentials,
    check_new_password,
    hash_password,
    issue_token,
    revoke_tokens,
)

router = APIRouter(prefix="/auth", tags=["auth"])

# Set to 1 when the site is served over HTTPS, so the cookie never travels unencrypted.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "0") == "1"


def user_read(user: User) -> UserRead:
    return UserRead(
        user_id=public_id(User, user.id),
        username=user.username,
        display_name=user.display_name,
        role=user.role,
        active=user.active,
        must_change_password=user.must_change_password,
        created_at=as_utc(user.created_at),
    )


def _address(request: Request) -> str:
    return request.client.host if request.client else ""


def _sign_in(
    body: Credentials, session: PublicSession, request: Request
) -> tuple[User, str, AuthToken]:
    user = check_credentials(session, body.username, body.password, _address(request))
    if user is None:
        known = session.scalar(
            select(User.id).where(User.username == body.username.strip().lower())
        )
        # The name itself is only kept for real accounts: people mistype passwords into it.
        session.add(AuditLog(user_id=known, operation="login_failed"))
        session.commit()
        raise DOEError("DOE_AUTH_REQUIRED", "帳號或密碼不正確。")
    token, row = issue_token(session, user)
    session.add(AuditLog(user_id=user.id, operation="login"))
    session.commit()
    return user, token, row


@router.get("/status")
def auth_status(session: PublicSession) -> AuthStatus:
    return AuthStatus(setup_required=session.scalar(select(User.id).limit(1)) is None)


@router.post("/token")
def create_token(body: Credentials, session: PublicSession, request: Request) -> TokenRead:
    """For programs: send the token as `Authorization: Bearer …`."""
    _, token, row = _sign_in(body, session, request)
    return TokenRead(access_token=token, expires_at=as_utc(row.expires_at))


@router.post("/session")
def create_browser_session(
    body: Credentials, session: PublicSession, request: Request, response: Response
) -> UserRead:
    """For the web interface: the token goes into a cookie that scripts cannot read."""
    user, token, _ = _sign_in(body, session, request)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=COOKIE_SECURE)
    return user_read(user)


@router.delete("/session", status_code=204)
def sign_out(session: SignedInSession, response: Response) -> None:
    """Revoke the token or cookie used for this request."""
    actor: Actor = session.info["actor"]
    session.delete(session.get(AuthToken, actor.token_id))
    session.add(AuditLog(user_id=actor.user_id, operation="logout"))
    session.commit()
    response.delete_cookie(COOKIE)


@router.get("/me")
def me(session: SignedInSession) -> UserRead:
    return user_read(session.get(User, session.info["actor"].user_id))


@router.post("/password")
def change_password(
    body: PasswordChange, session: SignedInSession, request: Request
) -> UserRead:
    """Change one's own password and sign out everywhere else."""
    actor: Actor = session.info["actor"]
    user = session.get(User, actor.user_id)
    if (
        check_credentials(session, user.username, body.current_password, _address(request))
        is None
    ):
        raise DOEError("DOE_INVALID_INPUT", "目前的密碼不正確。")
    if body.new_password == body.current_password:
        raise DOEError("DOE_INVALID_INPUT", "新密碼不可與目前的密碼相同。")
    check_new_password(body.new_password, user.username)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    revoke_tokens(session, user.id, keep=actor.token_id)
    session.commit()
    return user_read(user)
