from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel


class Criterion(RequestModel):
    """One quantity to optimize or limit: a fitted model or a formula over the factors."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    analysis_id: str | None = Field(default=None, examples=["ANL-0001"])
    formula: str | None = Field(default=None, examples=["165 / [水膠比] * 2.8 + 60"])
    unit: str | None = Field(default=None, max_length=40)
    goal: Literal["maximize", "minimize", "target", "range"]
    low: float | None = None
    high: float | None = None
    target: float | None = None
    importance: float = Field(default=1, ge=0.1, le=10)


class FactorLimit(RequestModel):
    low: float | None = None
    high: float | None = None
    levels: list[str] | None = Field(default=None, min_length=1)


class OptimizationCreate(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    criteria: list[Criterion] = Field(min_length=1, max_length=10)
    factor_limits: dict[str, FactorLimit] = Field(
        default_factory=dict, description="進一步縮小因子範圍（實際值）"
    )
    confirmation_batches: int = Field(default=3, ge=1, le=20)
    random_seed: int = Field(default=0, ge=0, le=2**32 - 1)


class EvaluateRequest(RequestModel):
    settings: dict[str, float | str] = Field(description="每個因子的實際值")


class CriterionResult(BaseModel):
    name: str
    unit: str | None
    source: Literal["model", "formula"]
    goal: str
    value: float
    desirability: float | None = Field(description="range 為限制條件，不計滿意度")
    satisfied: bool
    mean_interval: list[float] | None = Field(description="平均值的 95% 信賴區間")
    batch_interval: list[float] | None = Field(description="單一新拌次的 95% 預測區間")
    confirmation_interval: list[float] | None = Field(
        description="確認試驗各拌次平均值的 95% 預測區間"
    )


class Solution(BaseModel):
    settings: dict[str, float | str]
    desirability: float
    criteria: list[CriterionResult]


class OptimizationSummary(BaseModel):
    optimization_id: str = Field(examples=["OPT-0001"])
    design_id: str
    created_at: datetime
    created_by: str | None
    criteria: list[str]
    desirability: float


class OptimizationRead(OptimizationSummary):
    request: dict[str, Any]
    trace: dict[str, Any]
    solution: Solution
    pareto: list[dict[str, Any]]
    warnings: list[str]
