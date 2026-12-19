"""FastAPI dependencies for authentication (Phase B)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import Cookie, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.models.identity import SessionRecord, User
from app.services.auth_service import (
    SESSION_INVALID_ERROR,
    get_current_user_for_session,
    get_session_by_raw_token,
    touch_session_last_seen,
)


def _now_utc() -> datetime:
    return datetime.now(UTC)


def get_current_session_and_user(
    request: Request,
    db: Session = Depends(get_db),
    session_token: str | None = Cookie(default=None, alias=AUTH_SECURITY_SETTINGS.session_cookie_name),
) -> tuple[SessionRecord, User]:
    """Resolve and validate the current authenticated session and active user.

    Phase B: authentication only (no RBAC role checks here).
    """
    if not session_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=SESSION_INVALID_ERROR,
        )

    session = get_session_by_raw_token(db, raw_token=session_token, now=_now_utc())
    if session is None:
        # Do not distinguish expired/revoked/unknown to avoid leaking session state.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=SESSION_INVALID_ERROR,
        )

    user = get_current_user_for_session(db, session=session)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=SESSION_INVALID_ERROR,
        )

    # Throttled last_seen update; commit only when changed.
    changed = touch_session_last_seen(db, session=session, now=_now_utc())
    if changed:
        db.commit()

    # Attach lightweight context for handlers/auditing if needed.
    request.state.auth_session_id = session.id
    request.state.auth_user_id = user.id
    request.state.correlation_id = getattr(request.state, "correlation_id", uuid4())
    return session, user


def get_current_user(
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
) -> User:
    return current[1]


def get_current_session(
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
) -> SessionRecord:
    return current[0]
