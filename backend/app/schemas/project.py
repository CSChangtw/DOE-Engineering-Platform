from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str | None = None
    domain: str = "engineering_materials"

class ProjectRead(ProjectCreate):
    id: int
    model_config = {"from_attributes": True}
