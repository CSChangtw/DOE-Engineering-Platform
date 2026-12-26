"""Versions of the assistant's skills. A published version never changes, so that a
conversation can always be traced to the exact text it used."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, event, inspect
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, utc_now


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(10), unique=True)  # S00 to S16
    name: Mapped[str] = mapped_column(String(60), unique=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    # The version new conversations use. No foreign key: the two tables would need each other.
    current_id: Mapped[int | None]
    versions: Mapped[list["SkillVersion"]] = relationship(
        back_populates="skill", order_by="SkillVersion.id"
    )


class SkillVersion(Base):
    __tablename__ = "skill_versions"
    # The platform may later ship a number that was already used for a custom version.
    __table_args__ = (UniqueConstraint("skill_id", "origin", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"), index=True)
    version: Mapped[str] = mapped_column(String(20))
    origin: Mapped[str] = mapped_column(String(10))  # platform or custom
    status: Mapped[str] = mapped_column(String(10))  # draft, published or archived
    category: Mapped[str] = mapped_column(String(30))
    engine: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(String(500), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    created_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    skill: Mapped[Skill] = relationship(back_populates="versions")
    created_by: Mapped["User | None"] = relationship("User")  # noqa: F821

    @property
    def label(self) -> str:
        return f"{self.version}（自訂）" if self.origin == "custom" else self.version


@event.listens_for(SkillVersion, "before_update")
def _published_text_is_final(_mapper, _connection, row: SkillVersion) -> None:
    state = inspect(row).attrs
    before = state.status.history.deleted or [row.status]
    content = (state.version, state.description, state.text, state.engine, state.category)
    if before[0] != "draft" and any(item.history.has_changes() for item in content):
        raise RuntimeError("A published skill version cannot change; publish a new one.")


@event.listens_for(SkillVersion, "before_delete")
def _only_drafts_go(_mapper, _connection, row: SkillVersion) -> None:
    if row.status != "draft":
        raise RuntimeError("Only drafts can be deleted.")
