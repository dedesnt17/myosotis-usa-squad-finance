"""Central authorization service (Phase C).

Deny-by-default for users and agents. Reusable by API dependencies and services.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from uuid import UUID, uuid4

from fastapi import HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.agent_permissions import (
    AgentAction,
    AgentDataScope,
    CHAR_TRANSACTION_DRAFT_ALLOWED_FIELDS,
    CHAR_TRANSACTION_FORBIDDEN_FIELDS,
    agent_can_access_scope,
    agent_can_perform,
    agent_can_use_tool,
    is_known_agent,
    normalize_agent_key,
)
from app.core.permissions import (
    Permission,
    is_known_role,
    normalize_role,
    permissions_for_role,
    role_has_permission,
)
from app.models.identity import Agent, User
from app.services.audit_service import record_audit_event


class AuthorizationError(HTTPException):
    def __init__(self, detail: str = "Forbidden.") -> None:
        super().__init__(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _correlation_id(request: Request | None) -> UUID:
    if request is not None:
        value = getattr(request.state, "correlation_id", None)
        if isinstance(value, UUID):
            return value
        corr = uuid4()
        request.state.correlation_id = corr
        return corr
    return uuid4()


def _actor_user_id(request: Request | None, actor_user: User | None) -> UUID | None:
    if actor_user is not None:
        return actor_user.id
    if request is not None:
        value = getattr(request.state, "auth_user_id", None)
        if isinstance(value, UUID):
            return value
    return None


def _audit_denial(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: UUID | None = None,
    actor_user: User | None = None,
    request: Request | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    # Audit is best-effort but must not leak secrets and must not alter denial outcome.
    try:
        record_audit_event(
            db,
            actor_type="user" if (actor_user is not None or _actor_user_id(request, actor_user) is not None) else "system",
            actor_user_id=_actor_user_id(request, actor_user),
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            source_channel="web",
            correlation_id=_correlation_id(request),
            before=before,
            after=after,
        )
        db.commit()
    except Exception:
        db.rollback()
        # Never mask the authorization denial.


def _deny(
    db: Session,
    *,
    action: str,
    entity_type: str,
    actor_user: User | None,
    request: Request | None,
    after: dict[str, Any],
    entity_id: UUID | None = None,
) -> None:
    _audit_denial(
        db,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        actor_user=actor_user,
        request=request,
        after=after,
    )
    raise AuthorizationError()


def _normalize_role_or_deny(db: Session, *, actor_user: User | None, request: Request | None) -> str:
    role = normalize_role(getattr(actor_user, "role", None))
    if (
        actor_user is None
        or not bool(getattr(actor_user, "is_active", False))
        or not role
        or not is_known_role(role)
    ):
        _deny(
            db,
            action="auth.access_denied.role_unknown",
            entity_type="authorization",
            actor_user=actor_user,
            request=request,
            after={
                "reason": "unknown_missing_or_inactive_role",
                "role": getattr(actor_user, "role", None),
                "is_active": bool(getattr(actor_user, "is_active", False)) if actor_user is not None else None,
            },
        )
    return role


def require_user_permission(
    db: Session,
    *,
    actor_user: User | None,
    permission: Permission,
    request: Request | None = None,
    entity_type: str = "authorization",
    entity_id: UUID | None = None,
) -> User:
    role = _normalize_role_or_deny(db, actor_user=actor_user, request=request)
    if not isinstance(permission, Permission) or not role_has_permission(role, permission):
        _deny(
            db,
            action="auth.access_denied.permission",
            entity_type=entity_type,
            entity_id=entity_id,
            actor_user=actor_user,
            request=request,
            after={
                "reason": "permission_denied",
                "role": role,
                "permission": getattr(permission, "value", str(permission)),
            },
        )
    return actor_user  # type: ignore[return-value]


def authorize_owner_only_action(
    db: Session,
    *,
    actor_user: User | None,
    action_name: str,
    request: Request | None = None,
    entity_type: str = "authorization",
    entity_id: UUID | None = None,
) -> User:
    """Generic owner-only guard for future sensitive actions/endpoints."""
    role = _normalize_role_or_deny(db, actor_user=actor_user, request=request)
    if role != "owner":
        _deny(
            db,
            action="auth.access_denied.owner_only",
            entity_type=entity_type,
            entity_id=entity_id,
            actor_user=actor_user,
            request=request,
            after={"reason": "owner_only", "role": role, "action": action_name},
        )
    return actor_user  # type: ignore[return-value]


def _resolve_agent_or_deny(
    db: Session,
    *,
    agent_key: str | None,
    request: Request | None = None,
    action: str = "auth.access_denied.agent_unknown",
    context: dict[str, Any] | None = None,
) -> Agent:
    normalized = normalize_agent_key(agent_key)
    if not normalized or not is_known_agent(normalized):
        _audit_denial(
            db,
            action=action,
            entity_type="agent_authorization",
            request=request,
            after={"reason": "unknown_agent", "agent_key": agent_key, **(context or {})},
        )
        raise AuthorizationError()
    agent = db.query(Agent).filter(Agent.key == normalized).one_or_none()
    if agent is None or not bool(getattr(agent, "is_active", False)):
        _audit_denial(
            db,
            action="auth.access_denied.agent_inactive_or_missing",
            entity_type="agent_authorization",
            request=request,
            after={"reason": "agent_missing_or_inactive", "agent_key": normalized, **(context or {})},
        )
        raise AuthorizationError()
    return agent


def authorize_agent_action(
    db: Session,
    *,
    agent_key: str | None,
    action: AgentAction,
    request: Request | None = None,
    resource: str | None = None,
) -> Agent:
    agent = _resolve_agent_or_deny(db, agent_key=agent_key, request=request, context={"action": getattr(action, "value", str(action))})
    if not isinstance(action, AgentAction) or not agent_can_perform(agent.key, action):
        _audit_denial(
            db,
            action="auth.access_denied.agent_permission",
            entity_type="agent_authorization",
            request=request,
            after={
                "reason": "agent_action_denied",
                "agent_key": agent.key,
                "action": getattr(action, "value", str(action)),
                "resource": resource,
            },
        )
        raise AuthorizationError()
    return agent


def authorize_agent_tool(
    db: Session,
    *,
    agent_key: str | None,
    tool_name: str,
    request: Request | None = None,
) -> Agent:
    agent = _resolve_agent_or_deny(db, agent_key=agent_key, request=request, context={"tool_name": tool_name})
    if not agent_can_use_tool(agent.key, tool_name):
        _audit_denial(
            db,
            action="auth.access_denied.agent_tool",
            entity_type="agent_authorization",
            request=request,
            after={"reason": "agent_tool_denied", "agent_key": agent.key, "tool_name": tool_name},
        )
        raise AuthorizationError()
    return agent


def authorize_agent_scope(
    db: Session,
    *,
    agent_key: str | None,
    scope: AgentDataScope,
    request: Request | None = None,
) -> Agent:
    agent = _resolve_agent_or_deny(db, agent_key=agent_key, request=request, context={"scope": getattr(scope, "value", str(scope))})
    if not isinstance(scope, AgentDataScope) or not agent_can_access_scope(agent.key, scope):
        _audit_denial(
            db,
            action="auth.access_denied.agent_scope",
            entity_type="agent_authorization",
            request=request,
            after={"reason": "agent_scope_denied", "agent_key": agent.key, "scope": getattr(scope, "value", str(scope))},
        )
        raise AuthorizationError()
    return agent


def filter_payload_fields(
    db: Session,
    *,
    agent_key: str | None,
    payload: Mapping[str, Any],
    allowed_fields: frozenset[str],
    forbidden_fields: frozenset[str] = frozenset(),
    request: Request | None = None,
    resource: str,
) -> dict[str, Any]:
    """Whitelist-filter payload for agent writes. Denies when forbidden/unknown fields are present."""
    agent = _resolve_agent_or_deny(db, agent_key=agent_key, request=request, context={"resource": resource, "mode": "field_filter"})
    if not isinstance(payload, Mapping):
        _audit_denial(
            db,
            action="auth.access_denied.agent_payload_invalid",
            entity_type="agent_authorization",
            request=request,
            after={"reason": "payload_not_mapping", "agent_key": agent.key, "resource": resource},
        )
        raise AuthorizationError()

    keys = {str(k) for k in payload.keys()}
    forbidden_present = sorted(k for k in keys if k in forbidden_fields)
    unknown_present = sorted(k for k in keys if k not in allowed_fields)
    if forbidden_present or unknown_present:
        _audit_denial(
            db,
            action="auth.access_denied.agent_field",
            entity_type="agent_authorization",
            request=request,
            after={
                "reason": "field_not_allowed",
                "agent_key": agent.key,
                "resource": resource,
                "forbidden_fields": forbidden_present,
                "unknown_fields": unknown_present,
            },
        )
        raise AuthorizationError()

    return {k: payload[k] for k in payload.keys() if k in allowed_fields}


def authorize_char_transaction_draft_payload(
    db: Session,
    *,
    agent_key: str | None,
    payload: Mapping[str, Any],
    request: Request | None = None,
) -> dict[str, Any]:
    """Char-only helper: validates action + scope + strict field whitelist."""
    authorize_agent_action(db, agent_key=agent_key, action=AgentAction.FINANCE_DRAFT_CREATE, request=request, resource="transaction_draft")
    authorize_agent_scope(db, agent_key=agent_key, scope=AgentDataScope.TRANSACTIONS, request=request)
    return filter_payload_fields(
        db,
        agent_key=agent_key,
        payload=payload,
        allowed_fields=CHAR_TRANSACTION_DRAFT_ALLOWED_FIELDS,
        forbidden_fields=CHAR_TRANSACTION_FORBIDDEN_FIELDS,
        request=request,
        resource="transaction_draft",
    )
