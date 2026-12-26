from pydantic import BaseModel, Field

from app.schemas.account import ProjectRole
from app.schemas.base import RequestModel


class ProjectCreate(RequestModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    domain: str = Field(default="engineering_materials", min_length=1, max_length=80)


class ProjectRead(BaseModel):
    project_id: str = Field(examples=["PRJ-0001"])
    name: str
    description: str | None
    domain: str
    role: ProjectRole = Field(description="目前使用者在此專案的角色")
    created_by: str | None
