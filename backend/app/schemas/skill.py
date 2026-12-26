from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel


class SkillUpdate(RequestModel):
    enabled: bool


class SkillDraft(RequestModel):
    description: str = Field(min_length=1, max_length=300, description="AI 據此判斷何時載入")
    text: str = Field(min_length=1, max_length=20_000)
    change: Literal["patch", "minor", "major"] = Field(
        description="patch 修正文字、minor 增加內容、major 改變流程；決定新的版本號"
    )
    note: str = Field(default="", max_length=500, description="修改原因")


class SkillVersionSummary(BaseModel):
    version_id: str = Field(examples=["SKV-0001"])
    version: str
    origin: Literal["platform", "custom"]
    status: Literal["draft", "published", "archived"]
    current: bool = Field(description="新的對話是否使用此版本")
    note: str
    created_at: datetime
    created_by: str | None
    published_at: datetime | None


class SkillVersionRead(SkillVersionSummary):
    description: str
    text: str
    problems: list[str] = Field(description="與目前平台不符之處；有任何一項就不能發布")
    diff: list[str] = Field(description="與使用中版本的差異（unified diff）")


class SkillSummary(BaseModel):
    skill_id: str = Field(examples=["S15"])
    name: str
    category: str
    engine: str
    description: str
    enabled: bool
    version: str
    origin: Literal["platform", "custom"]
    newer: str | None = Field(description="平台附帶、但尚未採用的較新版本")


class SkillRead(SkillSummary):
    versions: list[SkillVersionSummary] = Field(description="新的在前；草稿只有管理員看得到")
