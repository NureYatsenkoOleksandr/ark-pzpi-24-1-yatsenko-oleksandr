"""Authentication and user accounts."""

from datetime import datetime

from pydantic import (
    BaseModel,
    EmailStr,
    Field,
)

from ..models import (
    Role,
)
from .base import In, Name, Out, Password, Patch


class LoginIn(In):
    email: EmailStr
    password: str = Field(max_length=128)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RegisterIn(In):
    email: EmailStr
    password: Password
    full_name: Name


class PasswordChangeIn(In):
    old_password: str = Field(max_length=128)
    new_password: Password


class UserCreate(RegisterIn):
    role: Role
    carrier_id: int | None = None


class UserPatch(Patch):
    full_name: Name | None = None
    role: Role | None = None
    carrier_id: int | None = None
    is_active: bool | None = None
    password: Password | None = None


class UserOut(Out):
    id: int
    email: str
    full_name: str
    role: Role
    carrier_id: int | None
    is_active: bool
    locked_until: datetime | None
    created_at: datetime
