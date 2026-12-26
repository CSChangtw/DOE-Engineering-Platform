"""The assistant's skills: SKILL.md files shipped with the platform, registered in the database
where administrators can publish their own versions and turn skills off."""

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.db.base import utc_now
from app.doe_engine.errors import DOEError
from app.models import AuditLog, Skill, SkillVersion

logger = logging.getLogger(__name__)

FOLDER = Path(__file__).parent / "skills"
CHANGES = ("major", "minor", "patch")


@dataclass(frozen=True)
class ShippedSkill:
    id: str
    name: str
    version: str
    category: str
    engine: str  # the Python module that does the calculations, or "none"
    description: str
    text: str


def _read(path: Path) -> ShippedSkill:
    match = re.fullmatch(r"---\n(.+?)\n---\n(.+)", path.read_text(encoding="utf-8"), re.DOTALL)
    if not match:
        raise ValueError(f"{path} has no front matter.")
    fields = dict(line.split(": ", 1) for line in match[1].splitlines())
    skill = ShippedSkill(**fields, text=match[2].strip())
    if skill.name != path.parent.name:
        raise ValueError(f"{path} is named {skill.name}.")
    return skill


@cache
def shipped() -> dict[str, ShippedSkill]:
    return {skill.name: skill for skill in map(_read, sorted(FOLDER.glob("*/SKILL.md")))}


def record(session: Session, operation: str, version: SkillVersion) -> None:
    """One line in the audit trail; `actor` is missing when the server itself acts."""
    actor = session.info.get("actor")
    session.add(
        AuditLog(
            user_id=actor.user_id if actor else None, operation=operation,
            object_type=SkillVersion.__tablename__, first_id=version.id, last_id=version.id,
            details={"name": f"{version.skill.name} {version.label}"},
        )
    )


def register(engine: Engine) -> None:
    """At startup, add the versions shipped with this release.

    A new release is used at once, unless an administrator chose another version.
    """
    with Session(engine) as session:
        for item in shipped().values():
            skill = session.scalar(select(Skill).where(Skill.name == item.name))
            if skill is None:
                skill = Skill(code=item.id, name=item.name)
                session.add(skill)
                session.flush()
            platform = [row for row in skill.versions if row.origin == "platform"]
            known = next((row for row in platform if row.version == item.version), None)
            if known is not None:
                if known.text != item.text or known.description != item.description:
                    logger.error("Skill %s changed without a new version number.", item.name)
                continue
            row = SkillVersion(
                skill=skill, version=item.version, origin="platform", status="published",
                category=item.category, engine=item.engine, description=item.description,
                text=item.text, published_at=utc_now(),
            )
            session.add(row)
            session.flush()
            followed = not platform or skill.current_id == platform[-1].id
            if followed:
                skill.current_id = row.id
                if platform:
                    record(session, "skill_publish", row)
        session.commit()


def next_version(versions: Iterable[str], change: str) -> str:
    """The number after the highest one, by Semantic Versioning."""
    numbers = list(max(tuple(map(int, version.split("."))) for version in versions))
    at = CHANGES.index(change)
    return ".".join(map(str, [*numbers[:at], numbers[at] + 1, *[0] * (2 - at)]))


# --- Conversations ---


def in_use(session: Session) -> dict[str, int]:
    """The versions a conversation starting now is tied to."""
    query = select(Skill.name, Skill.current_id).where(Skill.enabled)
    return {name: key for name, key in session.execute(query.order_by(Skill.code))}


def listing(session: Session, locked: dict[str, int]) -> tuple[tuple[str, str], ...]:
    """Names and descriptions, for the assistant's instructions."""
    query = select(SkillVersion).where(SkillVersion.id.in_(locked.values()))
    rows = {row.id: row for row in session.scalars(query)}
    # Sorted, because a JSON column does not promise to keep the order.
    return tuple((name, rows[key].description) for name, key in sorted(locked.items()))


def mentioned_tools(text: str) -> set[str]:
    return set(
        re.findall(r"\b(?:propose|get|preview|load|predict|recommend)_[a-z_]+", text, re.ASCII)
    )


def load(session: Session, name: str, tools: Iterable[str]) -> SkillVersion:
    """The version this conversation is tied to; turning a skill off works at once."""
    locked: dict[str, int] = session.info["skills"]
    if name not in locked:
        raise DOEError("DOE_NOT_FOUND", "沒有這個 Skill。", available=sorted(locked))
    row = session.get(SkillVersion, locked[name])
    if not row.skill.enabled:
        raise DOEError("DOE_NOT_FOUND", "這個 Skill 已由管理員停用，請不要使用。", name=name)
    unknown = mentioned_tools(row.text) - set(tools)
    if unknown:
        raise DOEError(
            "DOE_SKILL_VERSION_ERROR",
            "這個 Skill 版本與目前的平台不相容，請聯絡系統管理員。",
            name=name, version=row.label, unknown_tools=sorted(unknown),
        )
    return row
