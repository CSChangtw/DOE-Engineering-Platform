from fastapi import APIRouter
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.access import require_admin
from app.api.auth import user_read
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, parse_public_id, public_id, public_id_of_table
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import AuditLog, Project, ProjectMember, User
from app.schemas.account import AuditRead, MemberRead, MemberSet, UserCreate, UserRead, UserUpdate
from app.services.accounts import (
    check_new_password,
    hash_password,
    normalize_username,
    revoke_tokens,
)

router = APIRouter()


# --- Accounts (administrators) ---


@router.get("/users", tags=["users"])
def list_users(session: SessionDep, limit: Limit = 50, offset: Offset = 0) -> list[UserRead]:
    require_admin(session)
    query = select(User).order_by(User.id).limit(limit).offset(offset)
    return [user_read(user) for user in session.scalars(query)]


@router.post("/users", status_code=201, tags=["users"])
def create_user(body: UserCreate, session: SessionDep) -> UserRead:
    require_admin(session)
    username = normalize_username(body.username)
    check_new_password(body.password, username)
    user = User(
        username=username,
        display_name=body.display_name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        must_change_password=True,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError("DOE_CONFLICT", "此帳號已存在。", username=username) from exc
    return user_read(user)


@router.patch("/users/{user_id}", tags=["users"])
def update_user(user_id: str, body: UserUpdate, session: SessionDep) -> UserRead:
    require_admin(session)
    user = session.get(User, parse_public_id(User, user_id) or 0)
    if user is None:
        raise DOEError("DOE_NOT_FOUND", "找不到指定的資料。", id=user_id)
    own = user.id == session.info["actor"].user_id
    if own and (body.active is False or body.role == "member" or body.password is not None):
        # Another administrator must do it, so one always remains.
        raise DOEError(
            "DOE_INVALID_INPUT", "不能停用或降級自己；變更自己的密碼請使用變更密碼功能。"
        )
    if body.display_name is not None:
        user.display_name = body.display_name.strip()
    if body.role is not None:
        user.role = body.role
    if body.active is not None:
        user.active = body.active
    if body.password is not None:
        check_new_password(body.password, user.username)
        user.password_hash = hash_password(body.password)
        user.must_change_password = True
    if body.password is not None or body.active is False:
        revoke_tokens(session, user.id)
    session.commit()
    return user_read(user)


# --- Project members (project owners) ---


def _members(session: SessionDep, project: Project) -> list[MemberRead]:
    query = (
        select(ProjectMember)
        .where(ProjectMember.project_id == project.id)
        .order_by(ProjectMember.id)
    )
    return [
        MemberRead(
            user_id=public_id(User, member.user_id),
            username=member.user.username,
            display_name=member.user.display_name,
            role=member.role,
            active=member.user.active,
        )
        for member in session.scalars(query)
    ]


def _keep_an_owner(session: SessionDep, member: ProjectMember) -> None:
    others = session.scalar(
        select(func.count())
        .select_from(ProjectMember)
        .join(User, User.id == ProjectMember.user_id)
        .where(
            ProjectMember.project_id == member.project_id,
            ProjectMember.user_id != member.user_id,
            ProjectMember.role == "owner",
            User.active,  # someone who cannot sign in cannot look after the project
        )
    )
    if member.role == "owner" and not others:
        raise DOEError("DOE_INVALID_INPUT", "專案至少需要一位負責人，請先指定其他負責人。")


@router.get("/projects/{project_id}/members", tags=["members"])
def list_members(project_id: str, session: SessionDep) -> list[MemberRead]:
    return _members(session, get_by_public_id(session, Project, project_id))


@router.put("/projects/{project_id}/members", tags=["members"])
def set_member(project_id: str, body: MemberSet, session: SessionDep) -> list[MemberRead]:
    """Add a member or change their role."""
    project = get_by_public_id(session, Project, project_id, need="owner")
    user = session.scalar(select(User).where(User.username == body.username.lower()))
    if user is None or not user.active:
        raise DOEError("DOE_NOT_FOUND", "找不到此帳號，請先由管理員建立。", username=body.username)
    member = session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id, ProjectMember.user_id == user.id
        )
    )
    if member is None:
        session.add(ProjectMember(project_id=project.id, user_id=user.id, role=body.role))
    elif member.role != body.role:
        _keep_an_owner(session, member)
        member.role = body.role
    try:
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise DOEError("DOE_CONFLICT", "成員同時被其他人修改，請重試。") from exc
    return _members(session, project)


@router.delete("/projects/{project_id}/members/{user_id}", tags=["members"])
def remove_member(project_id: str, user_id: str, session: SessionDep) -> list[MemberRead]:
    project = get_by_public_id(session, Project, project_id, need="owner")
    member = session.scalar(
        select(ProjectMember).where(
            ProjectMember.project_id == project.id,
            ProjectMember.user_id == (parse_public_id(User, user_id) or 0),
        )
    )
    if member is None:
        raise DOEError("DOE_NOT_FOUND", "專案中沒有此成員。", id=user_id)
    _keep_an_owner(session, member)
    session.delete(member)
    session.commit()
    return _members(session, project)


# --- Audit trail ---


def _audit(session: SessionDep, query, limit: int, offset: int) -> list[AuditRead]:
    rows = session.scalars(query.order_by(AuditLog.id.desc()).limit(limit).offset(offset))
    result = []
    for row in rows:
        details = dict(row.details)
        if "user_id" in details:
            details["user"] = session.get(User, details.pop("user_id")).display_name
        result.append(
            AuditRead(
                created_at=as_utc(row.created_at),
                user=row.user.display_name if row.user else None,
                operation=row.operation,
                object_type=row.object_type,
                first=public_id_of_table(row.object_type, row.first_id),
                last=public_id_of_table(row.object_type, row.last_id),
                count=row.count,
                project_id=row.project_id and public_id(Project, row.project_id),
                details=details,
            )
        )
    return result


@router.get("/projects/{project_id}/audit", tags=["audit"])
def project_audit(
    project_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[AuditRead]:
    """What was done in a project, newest first (owners)."""
    project = get_by_public_id(session, Project, project_id, need="owner")
    query = select(AuditLog).where(AuditLog.project_id == project.id)
    return _audit(session, query, limit, offset)


@router.get("/audit", tags=["audit"])
def full_audit(session: SessionDep, limit: Limit = 50, offset: Offset = 0) -> list[AuditRead]:
    """Everything, including sign-ins and account changes (administrators)."""
    require_admin(session)
    return _audit(session, select(AuditLog), limit, offset)
