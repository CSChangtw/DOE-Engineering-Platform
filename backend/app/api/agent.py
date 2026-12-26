"""Conversations with the AI assistant. Members of the project can read them; only the person
who started one can go on with it and confirm its proposals."""

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.agents import master_agent, skills
from app.api.deps import Limit, Offset, SessionDep
from app.api.ids import get_by_public_id, parse_public_id, public_id
from app.db.base import as_utc
from app.doe_engine.errors import DOEError
from app.models import AgentAction, AgentTask, Project
from app.schemas.agent import (
    AgentActionRead,
    AgentEntry,
    AgentMessageCreate,
    AgentStatus,
    AgentTaskCreate,
    AgentTaskRead,
    AgentTaskSummary,
)

router = APIRouter(prefix="/agent", tags=["agent"])


def _summary_fields(task: AgentTask) -> dict[str, Any]:
    return {
        "task_id": public_id(AgentTask, task.id),
        "project_id": public_id(Project, task.project_id),
        "title": task.title,
        "status": task.status,
        "created_at": as_utc(task.created_at),
        "created_by": task.author,
        "pending": sum(action.status == "pending" for action in task.actions),
    }


def _action_read(action: AgentAction) -> AgentActionRead:
    return AgentActionRead(
        action_id=public_id(AgentAction, action.id),
        tool=action.tool,
        status=action.status,
        summary=action.summary,
        notes=action.notes,
        input=action.input,
        result_id=(action.result or {}).get("id"),
    )


def _read(task: AgentTask, session: SessionDep) -> AgentTaskRead:
    entries = []
    for message in task.messages:
        if message.source not in ("user", "assistant"):
            continue
        text = "\n\n".join(block["text"] for block in message.content if block["type"] == "text")
        actions = [_action_read(row) for row in task.actions if row.message_id == message.id]
        if text or actions:
            entries.append(
                AgentEntry(
                    source=message.source, text=text, created_at=as_utc(message.created_at),
                    actions=actions,
                )
            )
    mine = task.created_by_id == session.info["actor"].user_id
    return AgentTaskRead(
        **_summary_fields(task),
        error=task.error,
        can_continue=mine and session.info["project_role"] != "viewer",
        entries=entries,
    )


def _own_task(session: SessionDep, task_id: str) -> AgentTask:
    task = get_by_public_id(session, AgentTask, task_id)
    if task.created_by_id != session.info["actor"].user_id:
        raise DOEError("DOE_PERMISSION_DENIED", "只有開始這段對話的人可以繼續。")
    return task


@router.get("/status")
def agent_status(session: SessionDep) -> AgentStatus:
    return AgentStatus(
        configured=master_agent.model() is not None,
        model=master_agent.model(),
        tokens_this_month=master_agent.tokens_this_month(session),
        monthly_limit=master_agent.monthly_limit(),
    )


@router.post("/tasks", status_code=202)
def create_task(body: AgentTaskCreate, session: SessionDep) -> AgentTaskRead:
    """Start a conversation. The answer is written in the background: read the task again."""
    project = get_by_public_id(session, Project, body.project_id)
    master_agent.check_available(session)
    title = " ".join(body.message.split())
    title = title if len(title) <= 60 else title[:59] + "…"
    task = AgentTask(
        project_id=project.id, title=title, status="running", skills=skills.in_use(session)
    )
    session.add(task)
    session.flush()
    master_agent.add_message(session, task, "user", body.message)
    session.commit()
    result = _read(task, session)
    master_agent.start(session, task)
    return result


@router.get("/tasks")
def list_tasks(
    project_id: str, session: SessionDep, limit: Limit = 50, offset: Offset = 0
) -> list[AgentTaskSummary]:
    """Newest first."""
    project = get_by_public_id(session, Project, project_id)
    query = select(AgentTask).where(AgentTask.project_id == project.id)
    rows = session.scalars(query.order_by(AgentTask.id.desc()).limit(limit).offset(offset))
    return [AgentTaskSummary(**_summary_fields(row)) for row in rows]


@router.get("/tasks/{task_id}")
def get_task(task_id: str, session: SessionDep) -> AgentTaskRead:
    return _read(get_by_public_id(session, AgentTask, task_id), session)


@router.post("/tasks/{task_id}/messages", status_code=202)
def add_message(task_id: str, body: AgentMessageCreate, session: SessionDep) -> AgentTaskRead:
    task = _own_task(session, task_id)
    master_agent.check_available(session)
    if body.message is None and task.status != "failed":
        raise DOEError("DOE_INVALID_INPUT", "請輸入訊息。")
    master_agent.claim(session, task)
    if body.message is not None:
        master_agent.add_message(session, task, "user", body.message)
        session.commit()
    session.refresh(task)
    result = _read(task, session)
    master_agent.start(session, task)
    return result


def _decide(session: SessionDep, task_id: str, action_id: str, confirm: bool) -> AgentTaskRead:
    task = _own_task(session, task_id)
    key = parse_public_id(AgentAction, action_id)
    action = key and session.get(AgentAction, key)
    if not action or action.task_id != task.id:
        raise DOEError("DOE_NOT_FOUND", "找不到指定的資料。", id=action_id)
    master_agent.decide(session, task, action, confirm)
    session.expire_all()
    return _read(task, session)


@router.post("/tasks/{task_id}/actions/{action_id}/confirm")
def confirm_action(task_id: str, action_id: str, session: SessionDep) -> AgentTaskRead:
    """Carry out a proposal exactly as shown, with the user's own permissions."""
    return _decide(session, task_id, action_id, True)


@router.post("/tasks/{task_id}/actions/{action_id}/reject")
def reject_action(task_id: str, action_id: str, session: SessionDep) -> AgentTaskRead:
    return _decide(session, task_id, action_id, False)
