"""The assistant's loop: ask the AI service, run the tools it calls, repeat until it answers.

One conversation is one AgentTask. `claim` makes sure that only one thing happens in it at a time.
The history sent to the service is only ever appended to, which the service requires.
"""

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from typing import Any

import anthropic
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from app.agents import skills
from app.agents.instructions import instructions
from app.agents.tools import TOOLS, Proposal, compact, run_tool
from app.api.access import Actor
from app.api.ids import get_by_public_id, public_id
from app.db.base import utc_now
from app.doe_engine.errors import DOEError
from app.models import AgentAction, AgentMessage, AgentTask, AuditLog, Project, User

logger = logging.getLogger(__name__)

MAX_STEPS = 20
MAX_TOKENS = 16_000
BETAS = ["server-side-fallback-2026-07-01"]
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="agent")


class Stopped(Exception):
    """The turn cannot go on; the message is shown to the user."""


# --- Settings ---


def model() -> str | None:
    """The model to use, or None while the assistant is not set up."""
    return (os.getenv("ANTHROPIC_API_KEY") and os.getenv("AGENT_MODEL")) or None


def monthly_limit() -> int:
    return int(os.getenv("AGENT_MONTHLY_TOKENS") or 3_000_000)


def tokens_this_month(session: Session) -> int:
    start = utc_now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    query = select(func.coalesce(func.sum(AgentMessage.tokens), 0))
    return session.scalar(query.where(AgentMessage.created_at >= start))


def check_available(session: Session) -> None:
    if model() is None:
        raise DOEError("DOE_NOT_CONFIGURED", "AI 助理尚未設定，請聯絡系統管理員。")
    if tokens_this_month(session) >= monthly_limit():
        raise DOEError("DOE_CONFLICT", "AI 助理本月的用量已達上限，請聯絡系統管理員。")


@cache
def client() -> anthropic.Anthropic:
    return anthropic.Anthropic(timeout=300)


# --- One thing at a time ---


def claim(session: Session, task: AgentTask) -> None:
    """Mark the conversation as busy, or refuse if it already is."""
    changed = session.execute(
        update(AgentTask)
        .where(AgentTask.id == task.id, AgentTask.status != "running")
        .values(status="running", error=None, updated_at=utc_now())
        .execution_options(synchronize_session=False)
    )
    session.commit()
    if changed.rowcount == 0:
        raise DOEError("DOE_CONFLICT", "AI 助理還在處理上一個要求，請稍候。")


def release(session: Session, task: AgentTask, error: str | None = None) -> None:
    # Not through the object: this is no change a person made, so it has no place in the audit trail.
    session.execute(
        update(AgentTask)
        .where(AgentTask.id == task.id)
        .values(status="failed" if error else "idle", error=error, updated_at=utc_now())
        .execution_options(synchronize_session=False)
    )
    session.commit()


def recover_interrupted(engine: Engine) -> None:
    """At startup nothing can be running any more."""
    with Session(engine) as session:
        session.execute(
            update(AgentTask)
            .where(AgentTask.status == "running")
            .values(status="failed", error="伺服器曾重新啟動，處理中斷。")
        )
        session.commit()


def start(session: Session, task: AgentTask) -> None:
    """Answer in the background. The caller has claimed the conversation."""
    _pool.submit(_run, session.get_bind(), task.id, session.info["actor"].user_id)


# --- The turn ---


def _text(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def add_message(session: Session, task: AgentTask, source: str, text: str) -> None:
    session.add(AgentMessage(task_id=task.id, source=source, content=[_text(text)]))


def history(task: AgentTask, version: str) -> list[dict[str, Any]]:
    """The conversation as the service expects it.

    Its private reasoning is valid only under the exact instructions it was written with, so
    after an update of the platform all of it is left out.
    """
    answers = [message for message in task.messages if message.source == "assistant"]
    current = all(
        message.instructions_version == version and message.model == model() for message in answers
    )
    messages = []
    for message in task.messages:
        content = message.content
        if not current:
            hidden = ("thinking", "redacted_thinking", "fallback")
            content = [block for block in content if block["type"] not in hidden]
        if content:
            role = "assistant" if message.source == "assistant" else "user"
            messages.append({"role": role, "content": content})
    return messages


def _ask(task: AgentTask, told: tuple[str, list[dict[str, Any]], str]) -> Any:
    system, tools, version = told
    try:
        answer = client().beta.messages.create(
            model=model(),
            max_tokens=MAX_TOKENS,
            system=system,
            tools=tools,
            messages=history(task, version),
            output_config={"effort": "medium"},
            cache_control={"type": "ephemeral"},
            betas=BETAS,
            fallbacks="default",
        )
    except anthropic.AuthenticationError as exc:
        raise Stopped("AI 服務不接受目前的金鑰，請聯絡系統管理員。") from exc
    except anthropic.PermissionDeniedError as exc:
        raise Stopped("AI 服務的金鑰權限不足，請聯絡系統管理員。") from exc
    except anthropic.NotFoundError as exc:
        raise Stopped("找不到設定的 AI 模型，請聯絡系統管理員。") from exc
    except anthropic.RateLimitError as exc:
        raise Stopped("AI 服務目前忙碌或已達用量限制，請稍後再試。") from exc
    except anthropic.APIStatusError as exc:
        logger.error("AI service refused the request: %s", exc)
        if exc.status_code >= 500:
            raise Stopped("AI 服務暫時無法使用，請稍後再試。") from exc
        raise Stopped(f"AI 服務不接受這個要求：{exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise Stopped("無法連線到 AI 服務，請檢查伺服器的網路。") from exc
    return answer


def _tokens(usage: Any) -> int:
    """Everything billed at or near the full rate; re-read cached text costs almost nothing."""
    return usage.input_tokens + (usage.cache_creation_input_tokens or 0) + usage.output_tokens


def _kept(content: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """If another model took over midway, what the first one left unfinished must not go back."""
    last = max((i for i, block in enumerate(content) if block["type"] == "fallback"), default=-1)
    return [
        block for i, block in enumerate(content) if i > last or block["type"] in ("text", "fallback")
    ]


def _call(
    session: Session, project: Project, block: dict[str, Any]
) -> tuple[AgentAction, dict[str, Any], str]:
    """Run one tool call: its record, the result for the assistant, and the proposal's topic."""
    name, given, topic = block["name"], block["input"], ""
    known = given if isinstance(given, dict) else {}
    action = AgentAction(tool=name[:60], status="done", input=known, summary=name[:60], notes=[])
    try:
        found = run_tool(session, project, name, given)
        action.summary = found.summary
        if isinstance(found, Proposal):
            action.status, action.input, action.notes = "pending", found.body, found.notes
            topic = found.topic
            data = {"status": "等待使用者確認，尚未執行", "summary": found.summary, "check": found.data}
        else:
            data = found.data
    except DOEError as exc:
        action.status, action.notes, data = "error", [exc.message], exc.to_dict()
    text = data if isinstance(data, str) else json.dumps(compact(data), ensure_ascii=False, default=str)
    result = {"type": "tool_result", "tool_use_id": block["id"], "content": text}
    if action.status == "error":
        result["is_error"] = True
    action.result = {"topic": topic} if topic else None
    return action, result, topic


def _step(session: Session, task: AgentTask, project: Project, first: int) -> bool:
    """Ask once and store the answer together with its tool results. True if it is not done."""
    check_available(session)
    told = instructions(skills.listing(session, session.info["skills"]))
    session.commit()  # do not hold a transaction while waiting for the service
    answer = _ask(task, told)
    if answer.stop_reason not in ("end_turn", "tool_use", "stop_sequence"):
        # An unfinished answer may contain cut-off calls, so none of it is used.
        reasons = {
            "refusal": "AI 服務基於安全規則拒絕回答，請換個方式描述。",
            "max_tokens": "回答過長而中斷，請把問題縮小後再試。",
            "model_context_window_exceeded": "這段對話太長了，請開始新的對話。",
        }
        raise Stopped(reasons.get(answer.stop_reason, "AI 服務沒有完成回答，請再試一次。"))

    content = _kept([block.to_dict() for block in answer.content])
    calls = [block for block in content if block["type"] == "tool_use"]
    done = [_call(session, project, block) for block in calls]

    message = AgentMessage(
        task_id=task.id, source="assistant", content=content, model=model(),
        instructions_version=told[2], tokens=_tokens(answer.usage),
    )
    session.add(message)
    session.flush()
    for action, _, topic in done:
        if action.status == "pending":
            _replace_older(session, task, action.tool, topic, first)
        action.task_id, action.message_id = task.id, message.id
        session.add(action)
    if done:
        results = [result for _, result, _ in done]
        session.add(AgentMessage(task_id=task.id, source="tool", content=results))
    session.commit()
    session.expire(task)
    return bool(done)


def _replace_older(session: Session, task: AgentTask, tool: str, topic: str, first: int) -> None:
    """A new proposal replaces the one on the same topic from an earlier turn."""
    for old in pending(session, task):
        same = (old.result or {}).get("topic", "") == topic
        if old.tool == tool and same and old.message_id < first:
            old.status, old.decided_at = "replaced", utc_now()


def pending(session: Session, task: AgentTask) -> list[AgentAction]:
    query = select(AgentAction).where(
        AgentAction.task_id == task.id, AgentAction.status == "pending"
    )
    return list(session.scalars(query.order_by(AgentAction.id)))


def _locked_skills(session: Session, task: AgentTask) -> dict[str, int]:
    """The skill versions this conversation started with, whatever is published meanwhile."""
    if task.skills is None:  # it began before versions were kept
        chosen = skills.in_use(session)
        session.execute(update(AgentTask).where(AgentTask.id == task.id).values(skills=chosen))
        session.commit()
        session.refresh(task)
    return task.skills


def _run(engine: Engine, task_id: int, user_id: int) -> None:
    with Session(engine) as session:
        task = session.get(AgentTask, task_id)
        error = None
        try:
            user = session.get(User, user_id)
            if not user.active:
                raise Stopped("帳號已停用。")
            # Whatever the assistant is talked into, its tools can only read.
            session.info["actor"] = Actor(user_id, 0, user.role == "admin", need="viewer")
            project = get_by_public_id(session, Project, public_id(Project, task.project_id))
            session.info["skills"] = _locked_skills(session, task)
            session.info["user_text"] = "\n".join(
                block["text"]
                for message in task.messages if message.source == "user"
                for block in message.content
            )
            first = max((message.id for message in task.messages), default=0)
            for _ in range(MAX_STEPS):
                if not _step(session, task, project, first):
                    break
            else:
                raise Stopped("這次處理的步驟過多，已先停止。可以輸入「繼續」，或把問題縮小。")
        except Stopped as exc:
            error = str(exc)
        except DOEError as exc:
            error = exc.message
        except Exception:
            logger.exception("Agent task %s failed", task_id)
            error = "系統發生未預期的錯誤。"
        session.rollback()
        release(session, task, error)


# --- Decisions ---


def decide(session: Session, task: AgentTask, action: AgentAction, confirm: bool) -> None:
    """Carry out or drop a proposal, tell the assistant, and let it go on once all are decided.

    Runs in the user's own request, so the usual access checks and audit trail apply.
    """
    claim(session, task)
    going_on = False
    try:
        session.refresh(action)
        if action.status != "pending":
            raise DOEError("DOE_CONFLICT", "這個提案已經處理過了。")
        data: Any = None
        if confirm:
            project = session.get(Project, task.project_id)
            try:
                key, data = TOOLS[action.tool].carry_out(session, project, action.input)
                action.status, action.result = "confirmed", {"id": key}
                line = {"name": action.summary}
                session.add(AuditLog(
                    user_id=session.info["actor"].user_id, project_id=task.project_id,
                    operation="agent_confirm", object_type="agent_tasks", first_id=task.id,
                    last_id=task.id, details=line,
                ))
            except DOEError as exc:
                session.rollback()
                action.status, action.notes = "failed", [exc.message]
                data = exc.to_dict()
        else:
            action.status = "rejected"
        action.decided_at = utc_now()
        words = {"confirmed": "已確認並執行", "failed": "已確認，但執行失敗", "rejected": "不採用"}
        note = f"[平台通知] 使用者對提案「{action.summary}」：{words[action.status]}。"
        if data is not None:
            note += "\n" + json.dumps(compact(data), ensure_ascii=False, default=str)
        add_message(session, task, "platform", note)
        session.commit()
        waiting = pending(session, task)
        # After a refusal the user will say what they want instead.
        going_on = confirm and not waiting and model() is not None
    finally:
        if not going_on:
            session.rollback()
            release(session, task)
    if going_on:
        start(session, task)
