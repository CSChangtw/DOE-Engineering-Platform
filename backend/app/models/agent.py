"""Conversations with the AI assistant, kept apart from measured data."""

from datetime import datetime
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedBy, append_only, utc_now


class AgentTask(CreatedBy, Base):
    __tablename__ = "agent_tasks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20))  # running, idle or failed
    error: Mapped[str | None] = mapped_column(Text)
    # Skill versions in use, by name; fixed when the conversation starts.
    skills: Mapped[dict[str, int] | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    messages: Mapped[list["AgentMessage"]] = relationship(order_by="AgentMessage.id")
    actions: Mapped[list["AgentAction"]] = relationship(order_by="AgentAction.id")


class AgentMessage(Base):
    """One message exactly as exchanged with the AI service, which needs it back unchanged."""

    __tablename__ = "agent_messages"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("agent_tasks.id"), index=True)
    source: Mapped[str] = mapped_column(String(20))  # user, platform, tool or assistant
    content: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    # Answers only: what produced them, and what they cost.
    model: Mapped[str | None] = mapped_column(String(100))
    instructions_version: Mapped[str | None] = mapped_column(String(20))
    tokens: Mapped[int] = mapped_column(default=0)


class AgentAction(Base):
    """A tool the assistant used, or a change it proposed. Only a person can carry one out."""

    __tablename__ = "agent_actions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(ForeignKey("agent_tasks.id"), index=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("agent_messages.id"))
    tool: Mapped[str] = mapped_column(String(60))
    # done or error for reading; pending, confirmed, rejected, replaced or failed for proposals
    status: Mapped[str] = mapped_column(String(20))
    summary: Mapped[str] = mapped_column(Text)
    input: Mapped[dict[str, Any]] = mapped_column(JSON)
    notes: Mapped[list[str]] = mapped_column(JSON, default=list)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


append_only(AgentMessage)
