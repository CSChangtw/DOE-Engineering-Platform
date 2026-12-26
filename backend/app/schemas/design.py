from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.schemas.account import ProjectRole
from app.schemas.base import RequestModel
from app.schemas.constraint import ConstraintCreate
from app.schemas.factor import FactorCreate


class DesignCreate(RequestModel):
    project_id: str = Field(examples=["PRJ-0001"])
    method: str = Field(examples=["ccd"])
    model_order: int | None = Field(default=None, description="CCD 與 BBD 只接受 2")
    factors: list[FactorCreate] | None = Field(
        default=None, description="省略時使用專案的全部因子"
    )
    constraints: list[ConstraintCreate] | None = Field(
        default=None, max_length=10, description="省略時使用專案中與這些因子有關的限制"
    )
    design_options: dict[str, Any] = Field(
        default_factory=dict,
        description="引擎選項與 random_seed，見 documentation/DESIGN_ENGINES.md",
        examples=[{"center_points": 5, "alpha": "rotatable", "random_seed": 20261225}],
    )


class RunRead(BaseModel):
    run_order: int
    std_order: int
    replicate: int
    block: int | None
    point_type: str
    coded: dict[str, float]
    actual: dict[str, float | str]


class DesignSummary(BaseModel):
    design_id: str = Field(examples=["DSN-0001"])
    project_id: str
    method_id: str
    method: str
    design_size: int
    random_seed: int | None
    engine_version: str
    created_at: datetime
    created_by: str | None


class DesignRead(DesignSummary):
    role: ProjectRole = Field(description="目前使用者在此專案的角色")
    factors: list[dict[str, Any]]
    options: dict[str, Any]
    constraints: list[dict[str, Any]]
    details: dict[str, Any]
    warnings: list[str]
    design_matrix: list[RunRead]


class DesignPreview(BaseModel):
    design_size: int
    random_seed: int | None
    constraints: list[dict[str, Any]] = Field(description="套用的限制；保存時一併送出即得到相同設計")
    warnings: list[str]
    details: dict[str, Any]
    design_matrix: list[RunRead]


class DesignCheck(BaseModel):
    name: str
    passed: bool
    message: str


class DesignValidation(BaseModel):
    design_id: str
    passed: bool
    checks: list[DesignCheck]
    diagnostics: dict[str, Any] | None
    warnings: list[str]
