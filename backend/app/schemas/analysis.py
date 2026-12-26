from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel


class ModelSpec(RequestModel):
    type: Literal["linear", "quadratic"] = "quadratic"
    include_interactions: bool = True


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


class SurfaceRequest(RequestModel):
    x: str = Field(description="橫軸的連續因子")
    y: str = Field(description="縱軸的連續因子")
    fixed: dict[str, float | str] = Field(
        default_factory=dict, description="其餘因子的實際值；省略時連續因子取中心值"
    )


class SurfaceRead(BaseModel):
    x: list[float]
    y: list[float]
    fixed: dict[str, float | str]
    predicted: list[list[float | None]] = Field(
        description="predicted[j][i] 對應 y[j]、x[i]；試驗範圍外為 null"
    )
