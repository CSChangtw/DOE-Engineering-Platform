"""Stamp new records with their author and write the audit trail in the same transaction.

Sessions carry the signed-in user as `session.info["actor"]`; see app.api.deps.
"""

from collections import defaultdict
from typing import Any

from sqlalchemy import event, insert, inspect
from sqlalchemy.orm import Session

from app.db.base import CreatedBy, utc_now
from app.doe_engine.constraints import parse_constraint
from app.models import (
    AuditLog,
    ConfirmationMix,
    Experiment,
    Factor,
    FactorConstraint,
    Project,
    ProjectMember,
    User,
)

_SECRET = {"password_hash"}
_AUDITED = (
    CreatedBy, ConfirmationMix, Experiment, Factor, FactorConstraint, ProjectMember, User,
)


def _audited(row: Any) -> bool:
    return isinstance(row, _AUDITED)


def _details(operation: str, row: Any) -> dict[str, Any]:
    if operation == "update":
        return {
            attribute.key: "（已變更）" if attribute.key in _SECRET else attribute.value
            for attribute in inspect(row).attrs
            if attribute.key in row.__table__.columns and attribute.history.has_changes()
        }
    if isinstance(row, ProjectMember):
        return {"user_id": row.user_id, "role": row.role}
    if isinstance(row, Factor):
        return {"name": row.name}
    if isinstance(row, FactorConstraint):
        return {"name": parse_constraint(row.as_dict()).label}
    if isinstance(row, User):
        return {"username": row.username, "role": row.role}
    return {}


@event.listens_for(Session, "before_flush")
def _stamp_author(session: Session, *_: Any) -> None:
    actor = session.info.get("actor")
    if actor is not None:
        for row in session.new:
            if isinstance(row, CreatedBy):
                row.created_by_id = actor.user_id


@event.listens_for(Session, "after_flush")
def _record(session: Session, *_: Any) -> None:
    groups: dict[tuple, list[Any]] = defaultdict(list)
    changed = [row for row in session.dirty if session.is_modified(row, include_collections=False)]
    for operation, rows in (
        ("create", session.new), ("update", changed), ("delete", session.deleted),
    ):
        for row in rows:
            if _audited(row):
                groups[operation, type(row)].append(row)
    if not groups:
        return
    actor = session.info.get("actor")
    lines = []
    for (operation, model), rows in groups.items():
        ids = sorted(row.id for row in rows)
        if model is Project:
            project_id = rows[0].id
        else:
            project_id = getattr(rows[0], "project_id", None) or session.info.get("project_id")
        lines.append(
            {
                "created_at": utc_now(),
                "user_id": actor.user_id if actor else None,
                "project_id": None if model is User else project_id,
                "operation": operation,
                "object_type": model.__tablename__,
                "first_id": ids[0],
                "last_id": ids[-1],
                "count": len(ids),
                "details": _details(operation, rows[0]) if len(rows) == 1 else {},
            }
        )
    session.connection().execute(insert(AuditLog.__table__), lines)
