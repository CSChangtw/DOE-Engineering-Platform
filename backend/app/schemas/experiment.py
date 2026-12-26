import datetime as dt
from typing import Annotated

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

Label = Annotated[str, Field(min_length=1, max_length=40)]


class ExperimentCreate(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    run_order: int = Field(ge=1)
    # Lax: JSON has no date type, so an ISO string must be accepted.
    date: dt.date | None = Field(default=None, strict=False)
    notes: str | None = None


class ExperimentRead(BaseModel):
    experiment_id: str = Field(examples=["EXP-0001"])
    design_id: str
    run_order: int
    date: dt.date | None
    notes: str | None
    batches: list[str]


class ResponseRow(RequestModel):
    run_order: int = Field(ge=1)
    batch: Label = Field(description="獨立拌次編號，在同一試驗組合內唯一")
    specimen: Label = Field(description="試體編號，在同一拌次內唯一")
    value: float


class ResponseImport(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    response: str = Field(min_length=1, max_length=100, examples=["compressive_strength"])
    unit: str | None = Field(default=None, max_length=40, examples=["MPa"])
    age_days: float = Field(default=0, ge=0, description="齡期（天）；新拌性質為 0")
    rows: list[ResponseRow] = Field(min_length=1, max_length=10_000)


class WorksheetRow(BaseModel):
    run_order: int
    batch: str
    specimen: str
    value: float


class WorksheetData(BaseModel):
    rows: list[WorksheetRow]
    blank_rows: int


class ImportResult(BaseModel):
    design_id: str
    imported: int
    new_batches: int
    new_specimens: int
    runs_without_data: list[int]


class ResponseCorrection(RequestModel):
    value: float
    reason: str = Field(min_length=1, max_length=1000)


class ResponseRead(BaseModel):
    response_id: str = Field(examples=["RSP-0001"])
    run_order: int
    batch: str
    specimen: str
    response: str
    age_days: float
    unit: str | None
    value: float
    version: int
    correction_reason: str | None
    created_at: dt.datetime
    created_by: str | None
