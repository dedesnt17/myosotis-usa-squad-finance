"""User Management endpoints (F2-C, Owner-only)."""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.api.authz import require_permission
from app.core.csrf import CSRF_PURPOSE_AUTHENTICATED, validate_csrf, validate_origin
from app.core.database import get_db
from app.core.permissions import Permission
from app.models.identity import User
from app.schemas.users import (
    CreateUserRequest,
    ResetPasswordRequest,
    UpdateUserRequest,
    UserListItem,
    UserResponse,
    UsersListResponse,
)
from app.services import user_management_service

router = APIRouter(prefix="/api/v1/users", tags=["users"])


def _correlation_id(request: Request) -> UUID:
    value = getattr(request.state, "correlation_id", None)
    if isinstance(value, UUID):
        return value
    corr = uuid4()
    request.state.correlation_id = corr
    return corr


def _require_auth_session_id(request: Request) -> UUID:
    session_id = getattr(request.state, "auth_session_id", None)
    if not isinstance(session_id, UUID):
        from fastapi import HTTPException
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    return session_id


def _validate_mutation_request(request: Request) -> None:
    session_id = _require_auth_session_id(request)
    validate_origin(request)
    validate_csrf(request, expected_purpose=CSRF_PURPOSE_AUTHENTICATED, current_session_id=session_id)


@router.get("", response_model=UsersListResponse)
def list_users(
    _actor: User = Depends(require_permission(Permission.USER_MANAGE)),
    db: Session = Depends(get_db),
) -> UsersListResponse:
    users = user_management_service.list_users(db)
    return UsersListResponse(items=[UserListItem.model_validate(u) for u in users])


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserRequest,
    request: Request,
    actor: User = Depends(require_permission(Permission.USER_MANAGE)),
    db: Session = Depends(get_db),
) -> UserResponse:
    _validate_mutation_request(request)
    user = user_management_service.create_management_user(
        db,
        actor_user=actor,
        username=payload.username,
        display_name=payload.display_name,
        password=payload.password,
        role=payload.role,
        correlation_id=_correlation_id(request),
    )
    return UserResponse(user=UserListItem.model_validate(user))


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: UUID,
    payload: UpdateUserRequest,
    request: Request,
    actor: User = Depends(require_permission(Permission.USER_MANAGE)),
    db: Session = Depends(get_db),
) -> UserResponse:
    _validate_mutation_request(request)
    user = user_management_service.update_management_user(
        db,
        actor_user=actor,
        target_user_id=user_id,
        display_name=payload.display_name,
        role=payload.role,
        correlation_id=_correlation_id(request),
    )
    return UserResponse(user=UserListItem.model_validate(user))


@router.post("/{user_id}/reset-password", response_model=UserResponse)
def reset_password(
    user_id: UUID,
    payload: ResetPasswordRequest,
    request: Request,
    actor: User = Depends(require_permission(Permission.USER_MANAGE)),
    db: Session = Depends(get_db),
) -> UserResponse:
    _validate_mutation_request(request)
    user = user_management_service.reset_management_password(
        db,
        actor_user=actor,
        target_user_id=user_id,
        password=payload.password,
        correlation_id=_correlation_id(request),
    )
    return UserResponse(user=UserListItem.model_validate(user))


@router.post("/{user_id}/disable", response_model=UserResponse)
def disable_user(
    user_id: UUID,
    request: Request,
    actor: User = Depends(require_permission(Permission.USER_MANAGE)),
    db: Session = Depends(get_db),
) -> UserResponse:
    _validate_mutation_request(request)
    user = user_management_service.disable_management_user(
        db,
        actor_user=actor,
        target_user_id=user_id,
        correlation_id=_correlation_id(request),
    )
    return UserResponse(user=UserListItem.model_validate(user))


@router.post("/{user_id}/enable", response_model=UserResponse)
def enable_user(
    user_id: UUID,
    request: Request,
    actor: User = Depends(require_permission(Permission.USER_MANAGE)),
    db: Session = Depends(get_db),
) -> UserResponse:
    _validate_mutation_request(request)
    user = user_management_service.enable_management_user(
        db,
        actor_user=actor,
        target_user_id=user_id,
        correlation_id=_correlation_id(request),
    )
    return UserResponse(user=UserListItem.model_validate(user))
