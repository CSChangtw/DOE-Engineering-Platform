from typing import Annotated

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

FactorName = Annotated[str, Field(min_length=1, max_length=100)]


class ConstraintCreate(RequestModel):
    """low <= sum of multiplier × factor <= high, in the factors' own units."""

    terms: dict[FactorName, float] = Field(
        min_length=2, max_length=50, examples=[{"爐石粉": 1, "飛灰": 1}]
    )
    low: float | None = None
    high: float | None = Field(default=None, examples=[60])


class ConstraintRead(BaseModel):
    constraint_id: str = Field(examples=["LIM-0001"])
    label: str = Field(examples=["爐石粉 + 飛灰 ≤ 60"])
    terms: dict[str, float]
    low: float | None
    high: float | None
    missing_factors: list[str] = Field(description="已從專案刪除的因子；限制因此暫時無法檢查")
