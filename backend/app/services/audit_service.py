"""Audit logging helper (append-only).

Phase A: provides a small service function to write redacted audit events.
The audit_logs table is immutable (DB trigger enforced).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import String
from sqlalchemy.orm import Session

from app.core.security import redact_sensitive_data
from app.models.identity import AuditLog

ALLOWED_ACTOR_TYPES = {"user", "agent", "system"}
ALLOWED_SOURCE_CHANNELS = {"web", "whatsapp", "system"}

# Keep in sync with ORM/database limits in app.models.identity.AuditLog.
_AUDIT_FIELD_MAX_LENGTHS: dict[str, int] = {
    "action": 80,
    "entity_type": 64,
    "source_channel": 20,
    "actor_type": 16,
}


def _validate_text_field(name: str, value: Any, *, max_length: int | None = None) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string.")
    cleaned = value.strip()
    limit = max_length if max_length is not None else _AUDIT_FIELD_MAX_LENGTHS.get(name)
    if limit is not None and len(cleaned) > limit:
        raise ValueError(f"{name} exceeds maximum length of {limit} characters.")
    return cleaned


def _max_len_from_model(column_name: str, fallback: int) -> int:
    col = AuditLog.__table__.c[column_name]
    col_type = col.type
    if isinstance(col_type, String) and col_type.length is not None:
        return col_type.length
    return fallback


def record_audit_event(
    db: Session,
    *,
    actor_type: str,
    action: str,
    entity_type: str,
    source_channel: str,
    correlation_id: UUID,
    actor_user_id: UUID | None = None,
    actor_agent_id: UUID | None = None,
    entity_id: UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> AuditLog:
    """Create an immutable audit log row with sensitive fields redacted.

    This helper does not commit; caller controls transaction boundaries.
    """
    actor_type_clean = _validate_text_field("actor_type", actor_type)
    action_clean = _validate_text_field(
        "action", action, max_length=_max_len_from_model("action", 80)
    )
    entity_type_clean = _validate_text_field(
        "entity_type", entity_type, max_length=_max_len_from_model("entity_type", 64)
    )
    source_channel_clean = _validate_text_field("source_channel", source_channel)

    if actor_type_clean not in ALLOWED_ACTOR_TYPES:
        raise ValueError("Invalid actor_type for audit log.")
    if source_channel_clean not in ALLOWED_SOURCE_CHANNELS:
        raise ValueError("Invalid source_channel for audit log.")
    if not isinstance(correlation_id, UUID):
        raise ValueError("correlation_id must be a UUID.")
    if entity_id is not None and not isinstance(entity_id, UUID):
        raise ValueError("entity_id must be a UUID when provided.")
    if actor_user_id is not None and not isinstance(actor_user_id, UUID):
        raise ValueError("actor_user_id must be a UUID when provided.")
    if actor_agent_id is not None and not isinstance(actor_agent_id, UUID):
        raise ValueError("actor_agent_id must be a UUID when provided.")

    # Enforce actor consistency early (DB enforces too).
    if actor_type_clean == "user":
        if actor_user_id is None or actor_agent_id is not None:
            raise ValueError("User audit event requires actor_user_id only.")
    elif actor_type_clean == "agent":
        if actor_agent_id is None or actor_user_id is not None:
            raise ValueError("Agent audit event requires actor_agent_id only.")
    else:  # system
        if actor_user_id is not None or actor_agent_id is not None:
            raise ValueError("System audit event must not include actor IDs.")

    entry = AuditLog(
        actor_type=actor_type_clean,
        actor_user_id=actor_user_id,
        actor_agent_id=actor_agent_id,
        action=action_clean,
        entity_type=entity_type_clean,
        entity_id=entity_id,
        before_json=redact_sensitive_data(before) if before is not None else None,
        after_json=redact_sensitive_data(after) if after is not None else None,
        source_channel=source_channel_clean,
        correlation_id=correlation_id,
    )
    db.add(entry)
    db.flush()  # obtain DB-generated fields while keeping caller's transaction control
    return entry
