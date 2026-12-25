from pydantic import BaseModel, ConfigDict


class RequestModel(BaseModel):
    """Request body: unknown fields and implicit type conversions are errors."""

    model_config = ConfigDict(
        extra="forbid", strict=True, allow_inf_nan=False, str_strip_whitespace=True
    )
