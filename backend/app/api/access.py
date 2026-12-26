"""Who may do what. Projects are the unit of access; administrators may access all of them."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.doe_engine.errors import DOEError
from app.models import (
    AgentTask,
    Analysis,
    Confirmation,
    ConfirmationValue,
    Design,
    Experiment,
    Factor,
    FactorConstraint,
    Optimization,
    Project,
    ProjectMember,
    Report,
    ResponseValue,
    SignalAnalysis,
)

RANK = {"viewer": 1, "editor": 2, "owner": 3}


@dataclass(frozen=True)
class Actor:
    user_id: int
    token_id: int
    is_admin: bool
    # Role this request needs in the projects it touches.
    need: str


def read_only(endpoint: Callable) -> Callable:
    """Mark a POST endpoint that stores nothing, so viewers may use it."""
    endpoint.read_only = True
    return endpoint


def _project_id(session: Session, row: Any) -> int:
    """The project a record belongs to. Unknown types are refused rather than allowed."""
    match row:
        case Project():
            return row.id
        case Design() | Factor() | FactorConstraint() | AgentTask():
            return row.project_id
        case Analysis() | SignalAnalysis() | Optimization() | Confirmation() | Report():
            return session.get(Design, row.design_id).project_id
        case ConfirmationValue():
            return _project_id(session, session.get(Confirmation, row.confirmation_id))
        case Experiment():
            return session.get(Design, row.run.design_id).project_id
        case ResponseValue():
            return _project_id(session, row.specimen.batch.experiment)
    raise TypeError(f"No access rule for {type(row).__name__}")


def allowed(session: Session, row: Any, need: str | None = None) -> bool:
    """False if the user may not know the record exists; raises if their role is too low."""
    actor: Actor = session.info["actor"]
    project_id = _project_id(session, row)
    role = (
        "owner"
        if actor.is_admin
        else session.scalar(
            select(ProjectMember.role).where(
                ProjectMember.project_id == project_id, ProjectMember.user_id == actor.user_id
            )
        )
    )
    if role is None:
        return False
    need = need or actor.need
    if RANK[role] < RANK[need]:
        raise DOEError(
            "DOE_PERMISSION_DENIED", "您在此專案的權限不足。", role=role, required_role=need
        )
    session.info["project_id"] = project_id
    session.info["project_role"] = role
    return True


def require_admin(session: Session) -> None:
    if not session.info["actor"].is_admin:
        raise DOEError("DOE_PERMISSION_DENIED", "只有系統管理員可以執行此操作。")
