from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.base import RequestModel

ProjectRole = Literal["owner", "editor", "viewer"]
SystemRole = Literal["admin", "member"]
Password = Field(min_length=1, max_length=200, repr=False)


class PasswordModel(RequestModel):
    # Spaces at either end are part of a password.
    model_config = RequestModel.model_config | {"str_strip_whitespace": False}


class Credentials(PasswordModel):
    username: str = Field(min_length=1, max_length=60)
    password: str = Password


class PasswordChange(PasswordModel):
    current_password: str = Password
    new_password: str = Password


class UserCreate(PasswordModel):
    username: str = Field(min_length=1, max_length=60)
    display_name: str = Field(min_length=1, max_length=100, pattern=r"\S")
    password: str = Field(max_length=200, repr=False, description="初始密碼；首次登入須變更")
    role: SystemRole = "member"


class UserUpdate(PasswordModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"\S")
    password: str | None = Field(default=None, max_length=200, repr=False)
    role: SystemRole | None = None
    active: bool | None = None


class UserRead(BaseModel):
    user_id: str = Field(examples=["USR-0001"])
    username: str
    display_name: str
    role: SystemRole
    active: bool
    must_change_password: bool
    created_at: datetime


class TokenRead(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_at: datetime


class AuthStatus(BaseModel):
    setup_required: bool = Field(description="尚未建立任何管理員")


class MemberSet(RequestModel):
    username: str = Field(min_length=1, max_length=60)
    role: ProjectRole


class MemberRead(BaseModel):
    user_id: str
    username: str
    display_name: str
    role: ProjectRole
    active: bool


class AuditRead(BaseModel):
    created_at: datetime
    user: str | None = Field(description="null 表示命令列或系統")
    operation: str
    object_type: str | None
    first: str | None = Field(description="第一筆物件編號")
    last: str | None
    count: int
    project_id: str | None
    details: dict[str, Any]
