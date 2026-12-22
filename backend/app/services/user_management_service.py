"""User Management service (F2-C).

Owner-only operations enforced at API layer (RBAC + CSRF + Origin).
This service enforces business invariants and atomic DB/audit behavior.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permissions import normalize_role
from app.core.security import hash_password
from app.models.identity import SessionRecord, User
from app.services.audit_service import record_audit_event

MANAGEMENT_ROLE = "management"
OWNER_ROLE = "owner"
MIN_PASSWORD_LENGTH = 8


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _normalize_username(username: str) -> str:
    return username.strip()


def _validate_username(username: str) -> str:
    normalized = _normalize_username(username)
    if not normalized:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Username is required.")
    if len(normalized) > 64:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Username is too long.")
    # Conservative: allow letters, numbers, dot, underscore, dash. Avoid spaces/control chars.
    import re
    if not re.fullmatch(r"[A-Za-z0-9._-]+", normalized):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Username may only contain letters, numbers, dot, underscore, or dash.",
        )
    return normalized


def _validate_display_name(display_name: str) -> str:
    name = display_name.strip()
    if not name:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Display name is required.")
    if len(name) > 120:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Display name is too long.")
    return name


def _validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
        )
    if len(password) > 256:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Password is too long.")
    return password


def _validate_assignable_role(role: str) -> str:
    normalized = normalize_role(role)
    # Only management is assignable via user management API. Owner is never creatable/assignable.
    if normalized == OWNER_ROLE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Owner role cannot be assigned through User Management.",
        )
    if normalized != MANAGEMENT_ROLE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Role is not valid.",
        )
    return normalized


def _get_user_or_404(db: Session, user_id: UUID) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    return user


def _ensure_management_target(target: User, *, action: str) -> None:
    role = normalize_role(target.role)
    if role == OWNER_ROLE:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner account cannot be modified through User Management.",
        )
    if role != MANAGEMENT_ROLE:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Target user role is not allowed.")


def _ensure_not_self(actor_user: User, target: User) -> None:
    if actor_user.id == target.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You cannot perform this action on your own account.")


def _revoke_all_active_sessions_for_user(
    db: Session,
    *,
    user_id: UUID,
    now: datetime,
) -> int:
    """Revoke all active (not yet revoked, not expired) sessions for a user.

    Transaction-aware: NO commit. Caller owns transaction.
    Returns number of sessions revoked.
    """
    stmt = (
        update(SessionRecord)
        .where(
            SessionRecord.user_id == user_id,
            SessionRecord.revoked_at.is_(None),
            SessionRecord.expires_at > now,
        )
        .values(revoked_at=now)
    )
    result = db.execute(stmt)
    # SQLAlchemy returns rowcount for UPDATE; may be None on some drivers.
    return int(result.rowcount or 0)


def _user_snapshot(user: User) -> dict:
    return {
        "id": str(user.id),
        "username": user.username,
        "display_name": user.display_name,
        "role": user.role,
        "is_active": bool(user.is_active),
    }


def list_users(db: Session) -> list[User]:
    return list(db.execute(select(User).order_by(User.created_at.asc(), User.username.asc())).scalars().all())


def create_management_user(
    db: Session,
    *,
    actor_user: User,
    username: str,
    display_name: str,
    password: str,
    role: str = MANAGEMENT_ROLE,
    correlation_id: UUID | None = None,
) -> User:
    corr = correlation_id or uuid4()
    normalized_username = _validate_username(username)
    normalized_display_name = _validate_display_name(display_name)
    valid_password = _validate_password(password)
    validated_role = _validate_assignable_role(role)

    # Prevent duplicates early (friendly 409), DB unique still authoritative.
    existing = db.execute(select(User).where(User.username == normalized_username)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists.")

    now = _utcnow()
    user = User(
        username=normalized_username,
        display_name=normalized_display_name,
        password_hash=hash_password(valid_password),
        role=validated_role,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(user)
    try:
        db.flush()  # get id / catch unique constraint races
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=actor_user.id,
            action="user.created",
            entity_type="user",
            entity_id=user.id,
            source_channel="web",
            correlation_id=corr,
            before=None,
            after=_user_snapshot(user),
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        # Could be username race or role/index invariant.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Username already exists.")
    except Exception:
        db.rollback()
        raise
    db.refresh(user)
    return user


def update_management_user(
    db: Session,
    *,
    actor_user: User,
    target_user_id: UUID,
    display_name: str | None = None,
    role: str | None = None,
    correlation_id: UUID | None = None,
) -> User:
    corr = correlation_id or uuid4()
    target = _get_user_or_404(db, target_user_id)
    _ensure_not_self(actor_user, target)
    _ensure_management_target(target, action="update")

    if display_name is None and role is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one field must be provided.",
        )

    before = _user_snapshot(target)
    changed = False
    role_changed = False
    name_changed = False

    if role is not None:
        new_role = _validate_assignable_role(role)
        if normalize_role(target.role) != new_role:
            # Defense in depth: never allow assigning owner / escalating.
            if new_role == OWNER_ROLE:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Owner role cannot be assigned through User Management.")
            target.role = new_role
            role_changed = True
            changed = True

    if display_name is not None:
        new_name = _validate_display_name(display_name)
        if target.display_name != new_name:
            target.display_name = new_name
            name_changed = True
            changed = True

    if not changed:
        return target

    target.updated_at = _utcnow()
    db.add(target)
    try:
        if name_changed:
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=actor_user.id,
                action="user.updated",
                entity_type="user",
                entity_id=target.id,
                source_channel="web",
                correlation_id=corr,
                before=before,
                after=_user_snapshot(target),
            )
        if role_changed:
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=actor_user.id,
                action="user.role_changed",
                entity_type="user",
                entity_id=target.id,
                source_channel="web",
                correlation_id=corr,
                before=before,
                after=_user_snapshot(target),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(target)
    return target


def reset_management_password(
    db: Session,
    *,
    actor_user: User,
    target_user_id: UUID,
    password: str,
    correlation_id: UUID | None = None,
) -> User:
    corr = correlation_id or uuid4()
    target = _get_user_or_404(db, target_user_id)
    _ensure_not_self(actor_user, target)
    _ensure_management_target(target, action="reset_password")
    valid_password = _validate_password(password)

    now = _utcnow()
    before = _user_snapshot(target)
    target.password_hash = hash_password(valid_password)
    target.updated_at = now
    db.add(target)
    try:
        revoked_count = _revoke_all_active_sessions_for_user(db, user_id=target.id, now=now)
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=actor_user.id,
            action="user.password_reset",
            entity_type="user",
            entity_id=target.id,
            source_channel="web",
            correlation_id=corr,
            before=before,
            after={**_user_snapshot(target), "password_reset": True, "sessions_revoked_count": revoked_count},
        )
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=actor_user.id,
            action="user.sessions_revoked",
            entity_type="user",
            entity_id=target.id,
            source_channel="web",
            correlation_id=corr,
            before=None,
            after={"user_id": str(target.id), "revoked_count": revoked_count, "reason": "password_reset"},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(target)
    return target


def disable_management_user(
    db: Session,
    *,
    actor_user: User,
    target_user_id: UUID,
    correlation_id: UUID | None = None,
) -> User:
    corr = correlation_id or uuid4()
    target = _get_user_or_404(db, target_user_id)
    _ensure_not_self(actor_user, target)
    _ensure_management_target(target, action="disable")

    if not target.is_active:
        return target

    now = _utcnow()
    before = _user_snapshot(target)
    target.is_active = False
    target.updated_at = now
    db.add(target)
    try:
        revoked_count = _revoke_all_active_sessions_for_user(db, user_id=target.id, now=now)
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=actor_user.id,
            action="user.disabled",
            entity_type="user",
            entity_id=target.id,
            source_channel="web",
            correlation_id=corr,
            before=before,
            after={**_user_snapshot(target), "sessions_revoked_count": revoked_count},
        )
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=actor_user.id,
            action="user.sessions_revoked",
            entity_type="user",
            entity_id=target.id,
            source_channel="web",
            correlation_id=corr,
            before=None,
            after={"user_id": str(target.id), "revoked_count": revoked_count, "reason": "user_disabled"},
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(target)
    return target


def enable_management_user(
    db: Session,
    *,
    actor_user: User,
    target_user_id: UUID,
    correlation_id: UUID | None = None,
) -> User:
    corr = correlation_id or uuid4()
    target = _get_user_or_404(db, target_user_id)
    _ensure_not_self(actor_user, target)
    _ensure_management_target(target, action="enable")

    if target.is_active:
        return target

    now = _utcnow()
    before = _user_snapshot(target)
    target.is_active = True
    target.updated_at = now
    db.add(target)
    try:
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=actor_user.id,
            action="user.enabled",
            entity_type="user",
            entity_id=target.id,
            source_channel="web",
            correlation_id=corr,
            before=before,
            after=_user_snapshot(target),
        )
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(target)
    return target
