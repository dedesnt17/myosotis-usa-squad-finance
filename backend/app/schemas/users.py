"""Pydantic schemas for User Management (F2-C)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# Only roles that actually exist in DB/permission system. "owner" is never creatable/assignable via API.
AssignableRole = Literal["management"]


class UserListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    role: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    last_login_at: datetime | None = None


class UsersListResponse(BaseModel):
    status: str = "ok"
    items: list[UserListItem]


class UserResponse(BaseModel):
    status: str = "ok"
    user: UserListItem


class CreateUserRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    username: str = Field(..., min_length=1, max_length=64)
    display_name: str = Field(..., min_length=1, max_length=120)
    password: str = Field(..., min_length=8, max_length=256)
    role: AssignableRole = "management"


class UpdateUserRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    role: AssignableRole | None = None


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    password: str = Field(..., min_length=8, max_length=256)
