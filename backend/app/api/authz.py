"""API authorization dependencies (Phase C).

These are reusable FastAPI guards. Frontend is not the source of truth.
"""

from __future__ import annotations

from uuid import uuid4

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_session_and_user
from app.core.database import get_db
from app.core.permissions import Permission
from app.models.identity import SessionRecord, User
from app.services.authorization_service import require_user_permission


def require_permission(permission: Permission):
    """Return a dependency that enforces a single explicit permission (deny-by-default)."""

    def _dependency(
        request: Request,
        db: Session = Depends(get_db),
        current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    ) -> User:
        _session, user = current
        request.state.correlation_id = getattr(request.state, "correlation_id", uuid4())
        return require_user_permission(
            db,
            actor_user=user,
            permission=permission,
            request=request,
            entity_type="api_endpoint",
        )

    return _dependency


def require_owner():
    # Owner full-access in matrix; use explicit sensitive permission as owner gate foundation.
    return require_permission(Permission.SETTINGS_MANAGE)
