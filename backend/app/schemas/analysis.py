from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

Pair = Annotated[list[str], Field(min_length=2, max_length=2)]


class ModelSpec(RequestModel):
    """For mixture designs these are Scheffé models; the interaction fields do not apply."""

    type: Literal["linear", "quadratic", "cubic", "special_cubic"] = Field(
        default="quadratic", description="cubic 加入各連續因子的三次項；special_cubic 只適用於配方設計"
    )
    include_interactions: bool = True
    interactions: list[Pair] | None = Field(
        default=None,
        max_length=200,
        description="只納入這些二因子交互作用；省略時納入全部",
        examples=[[["水膠比", "爐石粉取代率"]]],
    )


class AnalysisOptions(RequestModel):
    """Sections to include in the result."""

    anova: bool = True
    residual_diagnostics: bool = True
    lack_of_fit: bool = True
    vif: bool = True
    cross_validation: bool = True


class Exclusion(RequestModel):
    response_id: str = Field(examples=["RSP-0001"])
    reason: str = Field(min_length=1, max_length=1000)


class AnalysisCreate(RequestModel):
    design_id: str = Field(examples=["DSN-0001"])
    project_id: str | None = Field(default=None, description="可省略；提供時須與設計相符")
    response: str = Field(examples=["compressive_strength"])
    age_days: float | None = Field(default=None, ge=0, description="只有一個齡期時可省略")
    model: ModelSpec = Field(default_factory=ModelSpec)
    analysis_options: AnalysisOptions = Field(default_factory=AnalysisOptions)
    use_actual_settings: bool = Field(
        default=True, description="有登錄實際配比的拌次以實際配比分析；false 則一律使用設計值"
    )
    exclude: list[Exclusion] = Field(default_factory=list)


class AnalysisSummary(BaseModel):
    analysis_id: str = Field(examples=["ANL-0001"])
    design_id: str
    response: str
    age_days: float
    created_at: datetime
    created_by: str | None


class AnalysisRead(AnalysisSummary):
    request: dict[str, Any]
    trace: dict[str, Any]
    data: list[dict[str, Any]]
    result: dict[str, Any]


class Point(BaseModel):
    kind: Literal["good", "info", "caution", "problem"]
    text: str


class InterpretationRead(BaseModel):
    """Written by fixed rules from the stored result; nothing is refitted or stored."""

    rules_version: str
    level: Literal["usable", "caution", "not_usable", "unknown"]
    verdict: str
    reliability: list[Point]
    effects: list[Point]
    next_steps: list[str]


class SurfaceRequest(RequestModel):
    x: str = Field(description="橫軸的連續因子")
    y: str = Field(description="縱軸的連續因子")
    fixed: dict[str, float | str] = Field(
        default_factory=dict, description="其餘因子的實際值；省略時連續因子取中心值"
    )
    balance: str | None = Field(
        default=None, description="配方設計：由哪個成分補足總量；不可固定此成分"
    )


class SurfaceRead(BaseModel):
    x: list[float]
    y: list[float]
    fixed: dict[str, float | str]
    balance: str | None = Field(default=None, description="配方設計中補足總量的成分")
    predicted: list[list[float | None]] = Field(
        description="predicted[j][i] 對應 y[j]、x[i]；試驗範圍外為 null"
    )
