"""Pydantic schemas for authentication endpoints (Phase B)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=256)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    display_name: str
    role: str
    is_active: bool
    last_login_at: datetime | None = None


class LoginResponse(BaseModel):
    status: str = "ok"
    user: UserPublic
    csrf_token: str


class LogoutResponse(BaseModel):
    status: str = "ok"
    csrf_token: str


class MeResponse(BaseModel):
    status: str = "ok"
    user: UserPublic
    session_expires_at: datetime


class CsrfTokenResponse(BaseModel):
    status: str = "ok"
    csrf_token: str
    header_name: str


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(..., min_length=1, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=256)


class ChangePasswordResponse(BaseModel):
    status: str = "ok"
    message: str
