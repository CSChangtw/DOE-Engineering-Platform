from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.access import Actor
from app.db.base import utc_now
from app.db.session import get_session
from app.doe_engine.errors import DOEError
from app.models import AuthToken, User
from app.services.accounts import token_digest

COOKIE = "doe_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

_bearer = HTTPBearer(auto_error=False, description="POST /auth/token 取得的 access_token")

# Only for endpoints that must work without signing in.
PublicSession = Annotated[Session, Depends(get_session)]


def _signed_in(
    request: Request,
    session: PublicSession,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Session:
    """Identify the user by bearer token or browser cookie, or refuse the request."""
    token = credentials.credentials if credentials else request.cookies.get(COOKIE)
    row = token and session.execute(
        select(AuthToken, User)
        .join(User, AuthToken.user_id == User.id)
        .where(
            AuthToken.token_hash == token_digest(token),
            AuthToken.expires_at > utc_now(),
            User.active,
        )
    ).first()
    if not row:
        raise DOEError("DOE_AUTH_REQUIRED", "請先登入。")
    # Browsers attach cookies to requests made by other pages, but such pages cannot add
    # this header: that would need a CORS permission this API never gives.
    if (
        credentials is None
        and request.method not in SAFE_METHODS
        and "x-requested-with" not in request.headers
    ):
        raise DOEError("DOE_PERMISSION_DENIED", "缺少 X-Requested-With 標頭。")
    reading = request.method in SAFE_METHODS or getattr(
        request.scope["endpoint"], "read_only", False
    )
    session.info["actor"] = Actor(
        user_id=row.User.id,
        token_id=row.AuthToken.id,
        is_admin=row.User.role == "admin",
        need="viewer" if reading else "editor",
    )
    session.info["must_change_password"] = row.User.must_change_password
    return session


SignedInSession = Annotated[Session, Depends(_signed_in)]


def _ready(session: SignedInSession) -> Session:
    if session.info["must_change_password"]:
        raise DOEError("DOE_PERMISSION_DENIED", "請先變更初始密碼。", must_change_password=True)
    return session


# The default for every endpoint: signed in, and project access checked by get_by_public_id.
SessionDep = Annotated[Session, Depends(_ready)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0, le=1_000_000_000)]
