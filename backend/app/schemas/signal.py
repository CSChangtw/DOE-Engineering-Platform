from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.analysis import Exclusion
from app.schemas.base import RequestModel

SignalGoal = Literal["larger", "smaller", "nominal"]


class SignalCreate(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    response: str = Field(examples=["compressive_strength"])
    age_days: float | None = Field(default=None, ge=0, description="只有一個齡期時可省略")
    goal: SignalGoal = Field(description="larger 望大、smaller 望小、nominal 望目")
    exclude: list[Exclusion] = Field(default_factory=list)


class SignalSummary(BaseModel):
    signal_id: str = Field(examples=["SNR-0001"])
    design_id: str
    response: str
    age_days: float
    goal: SignalGoal
    created_at: datetime
    created_by: str | None


class SignalRead(SignalSummary):
    request: dict[str, Any]
    trace: dict[str, Any]
    result: dict[str, Any]
