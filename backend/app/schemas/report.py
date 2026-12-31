from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

ReportFormat = Literal["docx", "pdf", "html"]


class ReportCreate(RequestModel):
    """Omitted lists select the latest records; an empty list selects none."""

    design_id: str = Field(examples=["DSN-0001"])
    title: str | None = Field(default=None, min_length=1, max_length=200)
    organization: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    analysis_ids: list[str] | None = Field(
        default=None, max_length=20, description="省略時為各量測項目最新的分析"
    )
    signal_ids: list[str] | None = Field(
        default=None, max_length=20, description="省略時為各量測項目最新的 S/N 比分析"
    )
    optimization_ids: list[str] | None = Field(
        default=None, max_length=10, description="省略時為最新的最佳化；所用的分析會自動納入"
    )
    confirmation_ids: list[str] | None = Field(
        default=None, max_length=20, description="省略時為所選最佳化的全部確認試驗"
    )


class ReportFileRead(BaseModel):
    format: ReportFormat
    size: int
    sha256: str


class ReportRead(BaseModel):
    report_id: str = Field(examples=["RPT-0001"])
    design_id: str
    title: str
    created_at: datetime
    created_by: str | None
    analysis_ids: list[str]
    signal_ids: list[str] = Field(default_factory=list)
    optimization_ids: list[str]
    confirmation_ids: list[str]
    files: list[ReportFileRead]
