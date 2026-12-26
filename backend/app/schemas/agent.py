from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel


class AgentStatus(BaseModel):
    configured: bool = Field(description="伺服器是否已設定 AI 服務的金鑰與模型")
    model: str | None
    tokens_this_month: int
    monthly_limit: int


class AgentTaskCreate(RequestModel):
    project_id: str = Field(examples=["PRJ-0001"])
    message: str = Field(min_length=1, max_length=8000)


class AgentMessageCreate(RequestModel):
    message: str | None = Field(
        default=None, min_length=1, max_length=8000, description="省略時重試上次失敗的回答"
    )


class AgentActionRead(BaseModel):
    action_id: str = Field(examples=["ACT-0001"])
    tool: str
    status: Literal[
        "done", "error", "pending", "confirmed", "rejected", "replaced", "failed"
    ]
    summary: str
    notes: list[str]
    input: dict[str, Any] = Field(description="提案確認後實際執行的內容")
    result_id: str | None = Field(description="確認後建立的紀錄")


class AgentEntry(BaseModel):
    """A message, or the tools used between two messages."""

    source: Literal["user", "assistant"]
    text: str
    created_at: datetime
    actions: list[AgentActionRead]


class AgentTaskSummary(BaseModel):
    task_id: str = Field(examples=["AGT-0001"])
    project_id: str
    title: str
    status: Literal["running", "idle", "failed"]
    created_at: datetime
    created_by: str | None
    pending: int = Field(description="等待確認的提案數")


class AgentTaskRead(AgentTaskSummary):
    error: str | None
    can_continue: bool = Field(description="目前使用者能否在此對話繼續發問與確認")
    entries: list[AgentEntry]
