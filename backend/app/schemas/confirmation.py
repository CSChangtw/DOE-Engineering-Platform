from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel
from app.schemas.experiment import Label
from app.schemas.mix import Reason
from app.schemas.optimization import Solution


class ConfirmationCreate(RequestModel):
    optimization_id: str = Field(examples=["OPT-0001"])
    settings: dict[str, float | str] | None = Field(
        default=None, description="預定配比；省略時採用最佳化的建議解"
    )
    batches: int | None = Field(
        default=None, ge=1, le=20, description="預定獨立拌次數；省略時採用最佳化的設定"
    )
    notes: str | None = Field(default=None, max_length=1000)


class ConfirmationMixRow(RequestModel):
    batch: Label
    actual: dict[str, float] = Field(description="每個連續因子的實際值")


class ConfirmationMixImport(RequestModel):
    rows: list[ConfirmationMixRow] = Field(min_length=1, max_length=100)
    reason: str | None = Reason


class ConfirmationValueRow(RequestModel):
    batch: Label
    specimen: Label
    value: float


class ConfirmationValueImport(RequestModel):
    analysis_id: str = Field(description="此數據要驗證的分析", examples=["ANL-0001"])
    rows: list[ConfirmationValueRow] = Field(min_length=1, max_length=1000)


class ConfirmationMixRead(BaseModel):
    batch: str
    actual: dict[str, float]
    version: int
    correction_reason: str | None
    superseded: bool
    created_at: datetime
    created_by: str | None


class ConfirmationValueRead(BaseModel):
    value_id: str = Field(examples=["CVL-0001"])
    analysis_id: str
    batch: str
    specimen: str
    value: float
    version: int
    correction_reason: str | None
    superseded: bool
    created_at: datetime
    created_by: str | None


class BatchCheck(BaseModel):
    batch: str
    mean: float
    specimens: int
    meets_goal: bool


class CriterionCheck(BaseModel):
    name: str
    unit: str | None
    source: Literal["model", "formula"]
    analysis_id: str | None
    goal: str
    predicted: float | None = Field(description="依各拌次實際配比計算的平均")
    interval: list[float] | None = Field(description="實測拌次數平均值的 95% 預測區間")
    measured: float | None = Field(description="各拌次平均值的平均")
    inside: bool | None = Field(description="實測平均是否在預測區間內")
    meets_goal: bool | None = Field(description="實測平均是否符合要求")
    batches: list[BatchCheck]


class ConfirmationSummary(BaseModel):
    confirmation_id: str = Field(examples=["CNF-0001"])
    optimization_id: str
    design_id: str
    created_at: datetime
    created_by: str | None
    settings: dict[str, float | str]
    planned_batches: int
    status: Literal["pending", "confirmed", "not_confirmed"]


class ConfirmationRead(ConfirmationSummary):
    notes: str | None
    planned: Solution
    checks: list[CriterionCheck]
    warnings: list[str]
    mixes: list[ConfirmationMixRead]
    values: list[ConfirmationValueRead]
