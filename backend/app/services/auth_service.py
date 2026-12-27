"""Authentication and session service (Phase B).

Uses existing Phase A primitives:
- Argon2id password verification
- secure session token generation
- SHA-256 session token hashing
- redacted audit logging
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.security import (
    generate_session_token,
    hash_password,
    hash_session_token,
    verify_password,
)
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.models.identity import SessionRecord, User
from app.services.audit_service import record_audit_event

GENERIC_LOGIN_ERROR = "Invalid username or password."
SESSION_INVALID_ERROR = "Authentication required."

# Precomputed Argon2id hash used only to reduce username-enumeration timing signal
# when a login references a non-existent or inactive account. Not a real credential.
_DUMMY_PASSWORD_HASH = (
    "$argon2id$v=19$m=65536,t=3,p=2$kQceL1DIrO3jt228QG07og"
    "$6iq7AhFUHSxqlA5S3F5RKNwmQ0zNHtbwg4srgucuQIs"
)


@dataclass(frozen=True)
class LoginResult:
    user: User
    session: SessionRecord
    raw_session_token: str


class AuthenticationError(ValueError):
    """Raised for safe auth failures that should map to 401."""


class LoginRateLimitError(Exception):
    """Raised when login attempts are temporarily rate-limited."""

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = max(1, int(retry_after_seconds))
        super().__init__("Too many login attempts. Please try again later.")


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _normalize_username(username: str) -> str:
    return username.strip()


def _is_session_active(session: SessionRecord, *, now: datetime | None = None) -> bool:
    current = now or _utcnow()
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        # Defensive; DB stores timestamptz.
        expires_at = expires_at.replace(tzinfo=UTC)
    if session.revoked_at is not None:
        return False
    return expires_at > current


def authenticate_user(db: Session, *, username: str, password: str) -> User:
    """Validate username/password without revealing which part failed."""
    normalized = _normalize_username(username)
    user = db.execute(
        select(User).where(User.username == normalized)
    ).scalar_one_or_none()

    # Always perform password verification work to reduce username-enumeration timing signal.
    if user is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        raise AuthenticationError(GENERIC_LOGIN_ERROR)

    if not user.is_active:
        # Do not authenticate inactive users; still verify password to keep timing similar.
        verify_password(password, user.password_hash)
        raise AuthenticationError(GENERIC_LOGIN_ERROR)

    if not verify_password(password, user.password_hash):
        raise AuthenticationError(GENERIC_LOGIN_ERROR)

    return user


def create_session(
    db: Session,
    *,
    user: User,
    device_metadata: dict | None = None,
    now: datetime | None = None,
) -> tuple[SessionRecord, str]:
    current = now or _utcnow()
    raw_token = generate_session_token(nbytes=AUTH_SECURITY_SETTINGS.session_token_bytes)
    token_hash = hash_session_token(raw_token)
    expires_at = current + timedelta(hours=AUTH_SECURITY_SETTINGS.session_absolute_ttl_hours)

    session = SessionRecord(
        user_id=user.id,
        session_token_hash=token_hash,
        device_metadata_json=device_metadata,
        created_at=current,
        expires_at=expires_at,
        last_seen_at=current,
    )
    db.add(session)
    db.flush()
    return session, raw_token


def login(
    db: Session,
    *,
    username: str,
    password: str,
    source_channel: str = "web",
    correlation_id: UUID | None = None,
    device_metadata: dict | None = None,
    now: datetime | None = None,
) -> LoginResult:
    """Authenticate user, create session, and write audit in same DB transaction."""
    current = now or _utcnow()
    corr = correlation_id or uuid4()
    normalized = _normalize_username(username)

    try:
        user = authenticate_user(db, username=normalized, password=password)
    except AuthenticationError:
        # Do not store password/token. Username is normalized; do not confirm existence.
        record_audit_event(
            db,
            actor_type="system",
            action="auth.login_failed",
            entity_type="user",
            source_channel=source_channel,
            correlation_id=corr,
            before=None,
            after={"username_input": normalized, "reason": "invalid_credentials_or_inactive"},
        )
        db.commit()
        raise

    session, raw_token = create_session(db, user=user, device_metadata=device_metadata, now=current)
    user.last_login_at = current
    record_audit_event(
        db,
        actor_type="user",
        actor_user_id=user.id,
        action="auth.login_success",
        entity_type="session",
        entity_id=session.id,
        source_channel=source_channel,
        correlation_id=corr,
        after={
            "user_id": str(user.id),
            "session_id": str(session.id),
            "expires_at": session.expires_at,
        },
    )
    db.commit()
    db.refresh(user)
    db.refresh(session)
    return LoginResult(user=user, session=session, raw_session_token=raw_token)


def get_session_by_raw_token(
    db: Session, *, raw_token: str, now: datetime | None = None
) -> SessionRecord | None:
    if not isinstance(raw_token, str) or not raw_token.strip():
        return None
    try:
        token_hash = hash_session_token(raw_token)
    except ValueError:
        return None
    session = db.execute(
        select(SessionRecord).where(SessionRecord.session_token_hash == token_hash)
    ).scalar_one_or_none()
    if session is None:
        return None
    if not _is_session_active(session, now=now):
        return None
    return session


def get_current_user_for_session(
    db: Session, *, session: SessionRecord
) -> User | None:
    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        return None
    return user


def touch_session_last_seen(
    db: Session, *, session: SessionRecord, now: datetime | None = None
) -> bool:
    """Update last_seen_at with throttling. Returns True when updated."""
    current = now or _utcnow()
    last_seen = session.last_seen_at
    if last_seen is not None:
        if last_seen.tzinfo is None:
            last_seen = last_seen.replace(tzinfo=UTC)
        delta = (current - last_seen).total_seconds()
        if delta < AUTH_SECURITY_SETTINGS.session_last_seen_update_seconds:
            return False
    session.last_seen_at = current
    db.add(session)
    return True


def revoke_session(
    db: Session,
    *,
    session: SessionRecord,
    source_channel: str = "web",
    correlation_id: UUID | None = None,
    reason: str = "logout",
    actor_user_id: UUID | None = None,
    now: datetime | None = None,
) -> SessionRecord:
    current = now or _utcnow()
    corr = correlation_id or uuid4()
    if session.revoked_at is None:
        session.revoked_at = current
        db.add(session)
        record_audit_event(
            db,
            actor_type="user" if actor_user_id else "system",
            actor_user_id=actor_user_id,
            action="auth.logout" if reason == "logout" else "auth.session_revoked",
            entity_type="session",
            entity_id=session.id,
            source_channel=source_channel,
            correlation_id=corr,
            after={
                "session_id": str(session.id),
                "user_id": str(session.user_id),
                "reason": reason,
                "revoked_at": current,
            },
        )
    db.commit()
    db.refresh(session)
    return session


def _revoke_other_active_sessions_for_user(
    db: Session,
    *,
    user_id: UUID,
    keep_session_id: UUID,
    now: datetime,
) -> int:
    """Revoke other active sessions for a user, keeping the current session.

    Transaction-aware: NO commit. Caller owns transaction.
    """
    stmt = (
        update(SessionRecord)
        .where(
            SessionRecord.user_id == user_id,
            SessionRecord.id != keep_session_id,
            SessionRecord.revoked_at.is_(None),
            SessionRecord.expires_at > now,
        )
        .values(revoked_at=now)
    )
    result = db.execute(stmt)
    return int(result.rowcount or 0)


class PasswordChangeError(ValueError):
    """Raised for safe password-change failures."""


class CurrentPasswordInvalidError(PasswordChangeError):
    """Raised when the current password is incorrect."""


def change_own_password(
    db: Session,
    *,
    user: User,
    current_session: SessionRecord,
    current_password: str,
    new_password: str,
    source_channel: str = "web",
    correlation_id: UUID | None = None,
    now: datetime | None = None,
) -> int:
    """Change the authenticated user's own password atomically.

    - Verifies current password.
    - Rejects invalid/new-equals-old password.
    - Updates password hash.
    - Revokes all other active sessions, keeps current session.
    - Records audit event without secrets.
    """
    current = now or _utcnow()
    corr = correlation_id or uuid4()

    if not isinstance(current_password, str) or not current_password:
        raise PasswordChangeError("Current password is required.")
    if not isinstance(new_password, str) or len(new_password) < 8 or len(new_password) > 256:
        raise PasswordChangeError("Password must be 8-256 characters.")

    # Verify current password (fail closed).
    if not verify_password(current_password, user.password_hash):
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=user.id,
            action="user.password_change_failed",
            entity_type="user",
            entity_id=user.id,
            source_channel=source_channel,
            correlation_id=corr,
            after={"reason": "current_password_invalid"},
        )
        db.commit()
        raise CurrentPasswordInvalidError("Current password is incorrect.")

    # Reject same password.
    if verify_password(new_password, user.password_hash):
        raise PasswordChangeError("New password must be different from current password.")

    before = {
        "id": str(user.id),
        "username": user.username,
        "role": user.role,
        "is_active": bool(user.is_active),
    }

    try:
        user.password_hash = hash_password(new_password)
        user.updated_at = current
        db.add(user)
        db.flush()

        revoked_count = _revoke_other_active_sessions_for_user(
            db,
            user_id=user.id,
            keep_session_id=current_session.id,
            now=current,
        )

        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=user.id,
            action="user.password_changed_self",
            entity_type="user",
            entity_id=user.id,
            source_channel=source_channel,
            correlation_id=corr,
            before=before,
            after={
                **before,
                "password_changed": True,
                "other_sessions_revoked_count": revoked_count,
                "current_session_preserved": True,
            },
        )
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=user.id,
            action="user.sessions_revoked",
            entity_type="user",
            entity_id=user.id,
            source_channel=source_channel,
            correlation_id=corr,
            before=None,
            after={
                "user_id": str(user.id),
                "revoked_count": revoked_count,
                "reason": "password_changed_self",
                "kept_session_id": str(current_session.id),
            },
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(user)
    return revoked_count
