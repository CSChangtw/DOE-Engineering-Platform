import datetime as dt

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel
from app.schemas.experiment import Label

Reason = Field(
    default=None, min_length=1, max_length=1000, description="更正已登錄的配比時必填"
)


class MixRow(RequestModel):
    run_order: int = Field(ge=1)
    batch: Label
    actual: dict[str, float] = Field(description="每個連續因子的實際值")


class MixImport(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    rows: list[MixRow] = Field(min_length=1, max_length=10_000)
    reason: str | None = Reason


class MixImportResult(BaseModel):
    imported: int
    warnings: list[str]


class MixRead(BaseModel):
    mix_id: str = Field(examples=["MIX-0001"])
    run_order: int
    batch: str
    actual: dict[str, float]
    version: int
    correction_reason: str | None
    created_at: dt.datetime
    created_by: str | None
