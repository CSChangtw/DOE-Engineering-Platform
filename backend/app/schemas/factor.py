from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

LevelText = Annotated[str, Field(min_length=1, max_length=100)]


class FactorCreate(RequestModel):
    """Continuous: `low`/`high`, `levels`, or both. Categorical: text `levels`.

    Mixture components: `low`/`high` are the least and the most allowed in the mix.
    """

    name: str = Field(min_length=1, max_length=100)
    type: Literal["continuous", "categorical", "mixture"] = "continuous"
    unit: str | None = Field(default=None, max_length=40)
    low: float | None = None
    high: float | None = None
    levels: list[float | LevelText] | None = None
    limit_min: float | None = None
    limit_max: float | None = None


class FactorRead(BaseModel):
    factor_id: str = Field(examples=["FAC-0001"])
    name: str
    type: str
    unit: str | None
    low: float | None
    high: float | None
    levels: list[float | str] | None
    limit_min: float | None
    limit_max: float | None
