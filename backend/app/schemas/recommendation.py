from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel
from app.schemas.constraint import ConstraintCreate
from app.schemas.factor import FactorCreate

Purpose = Literal[
    "screening", "comparison", "prediction", "optimization", "exploration", "robustness"
]


class RecommendationRequest(RequestModel):
    project_id: str = Field(examples=["PRJ-0001"])
    purpose: Purpose = Field(
        description="篩選重要因子、比較水準、建立預測模型、找最佳條件、初步探索、提高穩定性"
    )
    factors: list[FactorCreate] | None = Field(
        default=None, max_length=50, description="省略時使用專案的全部因子"
    )
    constraints: list[ConstraintCreate] | None = Field(
        default=None, max_length=10, description="省略時使用專案中與這些因子有關的限制"
    )
    max_runs: int | None = Field(
        default=None, ge=1, le=200, description="最多能做的獨立拌次數；省略時以 200 為上限"
    )
    region_known: bool = Field(
        default=True, description="已大致知道最佳條件的範圍；只影響 purpose=optimization"
    )
    avoid_extremes: bool = Field(
        default=False, description="所有連續因子同時處於高或低水準的組合做不出來；配方設計不適用"
    )
    mixture_total: float = Field(default=1, gt=0, description="配方設計的用量合計")


class CriterionScore(BaseModel):
    name: str
    weight: float
    score: float
    basis: str


class Recommendation(BaseModel):
    method_id: str
    method: str
    score: float = Field(description="推薦排序分數，不是統計上較優的機率")
    design_size: int
    design_options: dict[str, Any] = Field(description="可直接用於 /designs 的選項")
    reason: list[str]
    limitations: list[str]
    criteria: list[CriterionScore]


class ExcludedMethod(BaseModel):
    method_id: str
    method: str
    reason: str


class RecommendationResult(BaseModel):
    rules_version: str
    recommendations: list[Recommendation]
    excluded: list[ExcludedMethod]
    advice: list[str]
    requires_confirmation: bool = True
