"""The assistant's skills. Everyone may read what it is told; administrators manage it."""

import difflib
from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.agents.skill_checks import check
from app.agents.skills import next_version, record
from app.api.access import require_admin
from app.api.deps import SessionDep
from app.api.ids import parse_public_id, public_id
from app.db.base import as_utc, utc_now
from app.doe_engine.errors import DOEError
from app.models import Skill, SkillVersion
from app.schemas.skill import (
    SkillDraft,
    SkillRead,
    SkillSummary,
    SkillUpdate,
    SkillVersionRead,
    SkillVersionSummary,
)

router = APIRouter(prefix="/skills", tags=["skills"])


def _skill(session: SessionDep, skill_id: str, lock: bool = False) -> Skill:
    query = select(Skill).where(Skill.code == skill_id)
    skill = session.scalar(query.with_for_update() if lock else query)
    if skill is None:
        raise DOEError("DOE_NOT_FOUND", "找不到指定的資料。", id=skill_id)
    return skill


def _version(session: SessionDep, skill: Skill, version_id: str) -> SkillVersion:
    key = parse_public_id(SkillVersion, version_id)
    row = key and session.get(SkillVersion, key)
    hidden = row and row.status == "draft" and not session.info["actor"].is_admin
    if not row or row.skill_id != skill.id or hidden:
        raise DOEError("DOE_NOT_FOUND", "找不到指定的資料。", id=version_id)
    return row


def _current(skill: Skill) -> SkillVersion:
    return next(row for row in skill.versions if row.id == skill.current_id)


def _summary_fields(skill: Skill) -> dict[str, Any]:
    current = _current(skill)
    newest = [row for row in skill.versions if row.origin == "platform"][-1]
    return {
        "skill_id": skill.code,
        "name": skill.name,
        "category": current.category,
        "engine": current.engine,
        "description": current.description,
        "enabled": skill.enabled,
        "version": current.version,
        "origin": current.origin,
        "newer": newest.version if newest.id > current.id else None,
    }


def _version_fields(row: SkillVersion) -> dict[str, Any]:
    return {
        "version_id": public_id(SkillVersion, row.id),
        "version": row.version,
        "origin": row.origin,
        "status": row.status,
        "current": row.id == row.skill.current_id,
        "note": row.note,
        "created_at": as_utc(row.created_at),
        "created_by": row.created_by.display_name if row.created_by else None,
        "published_at": as_utc(row.published_at) if row.published_at else None,
    }


def _read(session: SessionDep, skill: Skill) -> SkillRead:
    rows = [
        row for row in reversed(skill.versions)
        if row.status != "draft" or session.info["actor"].is_admin
    ]
    return SkillRead(
        **_summary_fields(skill), versions=[SkillVersionSummary(**_version_fields(r)) for r in rows]
    )


def _problems(row: SkillVersion) -> list[str]:
    return list(check(row.category, row.engine, row.description, row.text))


def _version_read(row: SkillVersion) -> SkillVersionRead:
    current = _current(row.skill)
    diff = difflib.unified_diff(
        [current.description, *current.text.splitlines()],
        [row.description, *row.text.splitlines()],
        n=1, lineterm="",
    )
    return SkillVersionRead(
        **_version_fields(row), description=row.description, text=row.text,
        problems=_problems(row), diff=list(diff)[2:],
    )


@router.get("")
def list_skills(session: SessionDep) -> list[SkillSummary]:
    rows = session.scalars(select(Skill).order_by(Skill.code))
    return [SkillSummary(**_summary_fields(skill)) for skill in rows]


@router.get("/{skill_id}")
def get_skill(skill_id: str, session: SessionDep) -> SkillRead:
    return _read(session, _skill(session, skill_id))


@router.patch("/{skill_id}")
def update_skill(skill_id: str, body: SkillUpdate, session: SessionDep) -> SkillRead:
    """Turn a skill on or off. Off works at once, on is for new conversations."""
    require_admin(session)
    skill = _skill(session, skill_id, lock=True)
    if skill.enabled != body.enabled:
        skill.enabled = body.enabled
        record(session, "skill_enable" if body.enabled else "skill_disable", _current(skill))
        session.commit()
    return _read(session, skill)


@router.get("/{skill_id}/versions/{version_id}")
def get_skill_version(skill_id: str, version_id: str, session: SessionDep) -> SkillVersionRead:
    return _version_read(_version(session, _skill(session, skill_id), version_id))


def _fill(row: SkillVersion, skill: Skill, body: SkillDraft) -> None:
    taken = [other.version for other in skill.versions if other is not row]
    row.version = next_version(taken, body.change)
    row.description = body.description.strip()
    row.text = body.text.replace("\r\n", "\n").strip()
    row.note = body.note.strip()


@router.post("/{skill_id}/versions", status_code=201)
def create_skill_version(skill_id: str, body: SkillDraft, session: SessionDep) -> SkillVersionRead:
    """Store a draft. It is not used until it is published."""
    require_admin(session)
    skill = _skill(session, skill_id, lock=True)
    current = _current(skill)
    row = SkillVersion(
        origin="custom", status="draft", category=current.category, engine=current.engine,
        created_by_id=session.info["actor"].user_id,
    )
    _fill(row, skill, body)
    row.skill = skill
    session.add(row)
    session.flush()
    record(session, "create", row)
    session.commit()
    return _version_read(row)


def _draft(session: SessionDep, skill: Skill, version_id: str) -> SkillVersion:
    row = _version(session, skill, version_id)
    if row.status != "draft":
        raise DOEError("DOE_CONFLICT", "已發布的版本不能修改或刪除，請另建新版本。")
    return row


@router.put("/{skill_id}/versions/{version_id}")
def update_skill_version(
    skill_id: str, version_id: str, body: SkillDraft, session: SessionDep
) -> SkillVersionRead:
    require_admin(session)
    skill = _skill(session, skill_id, lock=True)
    row = _draft(session, skill, version_id)
    _fill(row, skill, body)
    record(session, "update", row)
    session.commit()
    return _version_read(row)


@router.delete("/{skill_id}/versions/{version_id}", status_code=204)
def delete_skill_version(skill_id: str, version_id: str, session: SessionDep) -> None:
    require_admin(session)
    row = _draft(session, _skill(session, skill_id, lock=True), version_id)
    record(session, "delete", row)
    session.delete(row)
    session.commit()


@router.post("/{skill_id}/versions/{version_id}/publish")
def publish_skill_version(skill_id: str, version_id: str, session: SessionDep) -> SkillRead:
    """Use this version from now on. An earlier version can be chosen again the same way."""
    require_admin(session)
    skill = _skill(session, skill_id, lock=True)
    row = _version(session, skill, version_id)
    if problems := _problems(row):
        raise DOEError(
            "DOE_SKILL_VERSION_ERROR", "這個版本沒有通過檢查，不能發布。", problems=problems
        )
    if skill.current_id != row.id:
        row.status = "published"
        row.published_at = row.published_at or utc_now()
        skill.current_id = row.id
        record(session, "skill_publish", row)
        session.commit()
    return _read(session, skill)


@router.post("/{skill_id}/versions/{version_id}/archive")
def archive_skill_version(skill_id: str, version_id: str, session: SessionDep) -> SkillRead:
    """Put an old version away. Conversations that started with it can still go on."""
    require_admin(session)
    skill = _skill(session, skill_id, lock=True)
    row = _version(session, skill, version_id)
    if row.id == skill.current_id or row.status == "draft":
        raise DOEError("DOE_CONFLICT", "使用中的版本與草稿不能封存。")
    if row.status != "archived":
        row.status = "archived"
        record(session, "skill_archive", row)
        session.commit()
    return _read(session, skill)
