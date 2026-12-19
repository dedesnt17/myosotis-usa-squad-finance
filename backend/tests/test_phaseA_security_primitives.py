"""Phase A tests: security primitives (Auth & RBAC V1).

Covers:
- Argon2id password hashing/verification
- Session token generation/hashing
- Sensitive data redaction
- Audit service helper (redaction + append-only write path)
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.security import (
    MIN_SESSION_TOKEN_BYTES,
    REDACTED_VALUE,
    generate_session_token,
    hash_password,
    hash_session_token,
    password_needs_rehash,
    redact_sensitive_data,
    verify_password,
    verify_session_token_hash,
)
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.services.audit_service import record_audit_event
from app.models.identity import AuditLog


class DummyStatus(Enum):
    ACTIVE = "active"


class UnsupportedCustomObject:
    pass


def _insert_test_user(session: Session, *, role: str = "owner") -> UUID:
    suffix = uuid4().hex[:8]
    username = f"phasea_{suffix}"
    session.execute(
        text(
            """
            INSERT INTO users (username, password_hash, display_name, role, is_active)
            VALUES (:username, :password_hash, :display_name, :role, TRUE)
            """
        ),
        {
            "username": username,
            "password_hash": hash_password("TempPass!123"),
            "display_name": f"Phase A {role.title()}",
            "role": role,
        },
    )
    return session.execute(
        text("SELECT id FROM users WHERE username = :u"), {"u": username}
    ).scalar_one()


def _insert_test_agent(session: Session, *, key: str = "ran") -> UUID:
    allowed = {
        "ran": "content_draft_only",
        "char": "finance_draft_only",
        "racha": "finance_readonly",
    }
    if key not in allowed:
        raise ValueError("Test agent key must be one of Schema V1.3 allowed values.")
    existing = session.execute(
        text("SELECT id FROM agents WHERE key = :k"), {"k": key}
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    session.execute(
        text(
            """
            INSERT INTO agents (key, display_name, role_description, access_scope, is_active)
            VALUES (:key, :display_name, :role_description, :access_scope, TRUE)
            """
        ),
        {
            "key": key,
            "display_name": f"{key.title()} Test",
            "role_description": "Phase A test agent",
            "access_scope": allowed[key],
        },
    )
    return session.execute(text("SELECT id FROM agents WHERE key = :k"), {"k": key}).scalar_one()


def test_password_hashing_uses_argon2id_and_does_not_store_plaintext() -> None:
    plain = "OwnerPassword!123"
    hashed = hash_password(plain)

    assert hashed != plain
    assert plain not in hashed
    assert hashed.startswith("$argon2id$")


def test_password_hashing_rejects_empty_or_non_string() -> None:
    with pytest.raises(ValueError):
        hash_password("")
    with pytest.raises(ValueError):
        hash_password(None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        hash_password(12345)  # type: ignore[arg-type]


def test_password_verification_success_and_failure() -> None:
    plain = "CorrectHorseBatteryStaple!123"
    hashed = hash_password(plain)

    assert verify_password(plain, hashed) is True
    assert verify_password("wrong-password", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password(plain, "") is False
    assert verify_password(plain, "not-a-valid-hash") is False


def test_password_needs_rehash_for_invalid_hash_and_false_for_fresh_hash() -> None:
    assert password_needs_rehash("invalid") is True
    fresh_hash = hash_password("FreshPass!123")
    assert password_needs_rehash(fresh_hash) is False


def test_session_token_generation_is_random_and_meets_entropy_minimum() -> None:
    token_a = generate_session_token()
    token_b = generate_session_token()

    assert token_a != token_b
    assert isinstance(token_a, str)
    # token_urlsafe(32) yields 43 chars (no padding). Must be non-trivial length.
    assert len(token_a) >= 43
    assert AUTH_SECURITY_SETTINGS.session_token_bytes >= MIN_SESSION_TOKEN_BYTES

    with pytest.raises(ValueError):
        generate_session_token(nbytes=16)


def test_session_token_hash_is_sha256_hex_and_consistent() -> None:
    token = "test-session-token-raw-value"
    digest1 = hash_session_token(token)
    digest2 = hash_session_token(token)

    assert digest1 == digest2
    assert len(digest1) == 64
    assert all(c in "0123456789abcdef" for c in digest1)
    assert digest1 != token
    assert verify_session_token_hash(token, digest1) is True
    assert verify_session_token_hash("different-token", digest1) is False


def test_session_token_hash_rejects_empty_or_whitespace_only() -> None:
    with pytest.raises(ValueError):
        hash_session_token("")
    with pytest.raises(ValueError):
        hash_session_token("   ")


def test_verify_session_token_hash_rejects_invalid_expected_hash_or_token() -> None:
    token = "valid-token"
    valid_hash = hash_session_token(token)

    assert verify_session_token_hash("", valid_hash) is False
    assert verify_session_token_hash("   ", valid_hash) is False
    assert verify_session_token_hash(token, "") is False
    assert verify_session_token_hash(token, "   ") is False
    assert verify_session_token_hash(token, "not-a-hash") is False
    assert verify_session_token_hash(token, "A" * 64) is False  # uppercase invalid for our format
    assert verify_session_token_hash(token, "g" * 64) is False
    assert verify_session_token_hash(token, "abc123") is False
    assert verify_session_token_hash(token, 123) is False  # type: ignore[arg-type]
    assert verify_session_token_hash(None, valid_hash) is False  # type: ignore[arg-type]


def test_raw_session_token_and_password_not_emitted_to_logs(caplog: pytest.LogCaptureFixture) -> None:
    plain_password = "SuperSecretPassword!123"
    raw_token = generate_session_token()

    # Capture logs from our security module namespace.
    with caplog.at_level(logging.DEBUG, logger="app.core.security"):
        hashed_pw = hash_password(plain_password)
        assert verify_password(plain_password, hashed_pw) is True
        assert verify_password("wrong", hashed_pw) is False
        token_hash = hash_session_token(raw_token)
        assert verify_session_token_hash(raw_token, token_hash) is True

    # Ensure no raw secret material appears in captured logs.
    for record in caplog.records:
        message = record.getMessage()
        assert plain_password not in message
        assert raw_token not in message
        # hashed password / token hash may appear only if explicitly logged (we don't),
        # but raw values must never appear.


def test_redact_sensitive_data_masks_credentials_recursively() -> None:
    payload = {
        "username": "owner",
        "password": "topsecret",
        "nested": {
            "session_token": "raw-token-value",
            "api_key": "abc123",
            "safe_note": "ok",
        },
        "items": [
            {"Authorization": "Bearer xyz"},
            {"display_name": "Dhe"},
        ],
        "db_password": "pg-secret",
    }

    redacted = redact_sensitive_data(payload)

    assert redacted["username"] == "owner"
    assert redacted["password"] == REDACTED_VALUE
    assert redacted["db_password"] == REDACTED_VALUE
    assert redacted["nested"]["session_token"] == REDACTED_VALUE
    assert redacted["nested"]["api_key"] == REDACTED_VALUE
    assert redacted["nested"]["safe_note"] == "ok"
    assert redacted["items"][0]["Authorization"] == REDACTED_VALUE
    assert redacted["items"][1]["display_name"] == "Dhe"
    # Original must not be mutated
    assert payload["password"] == "topsecret"
    assert payload["nested"]["session_token"] == "raw-token-value"


def test_redact_sensitive_data_normalizes_jsonb_safe_types_and_is_deterministic() -> None:
    dt = datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    uid = uuid4()
    payload = {
        "when": dt,
        "id": uid,
        "amount": Decimal("12345.6700"),
        "status": DummyStatus.ACTIVE,
        "tuple": ({"ok": True}, 1),
        "set": {"b", "a"},
        "nested": {"secret": "hide", "decimal": Decimal("0.01")},
    }

    redacted = redact_sensitive_data(payload)

    assert redacted["when"] == dt.isoformat()
    assert redacted["id"] == str(uid)
    assert redacted["amount"] == "12345.6700"
    assert redacted["status"] == "active"
    assert redacted["tuple"] == [{"ok": True}, 1]
    assert redacted["set"] == ["a", "b"]  # deterministic order
    assert redacted["nested"]["secret"] == REDACTED_VALUE
    assert redacted["nested"]["decimal"] == "0.01"
    # Original not mutated
    assert isinstance(payload["tuple"], tuple)
    assert isinstance(payload["set"], set)


def test_redact_sensitive_data_rejects_unsupported_custom_object() -> None:
    with pytest.raises(TypeError, match="Unsupported audit payload type"):
        redact_sensitive_data({"bad": UnsupportedCustomObject()})


def test_audit_service_redacts_sensitive_payload_before_insert(test_engine) -> None:
    """Audit helper must redact sensitive keys and persist safe data to audit_logs."""
    raw_token = "raw-session-token-should-not-be-stored"
    raw_password = "plaintext-password-should-not-be-stored"
    correlation_id = uuid4()

    with Session(test_engine) as db:
        # Create a real user for FK-valid actor (uses test DB only; schema already migrated by fixture).
        user_id = _insert_test_user(db, role="owner")

        entry = record_audit_event(
            db,
            actor_type="user",
            actor_user_id=user_id,
            action="auth.login_success",
            entity_type="session",
            source_channel="web",
            correlation_id=correlation_id,
            before=None,
            after={
                "username": "owner_test",
                "password": raw_password,
                "session_token": raw_token,
                "device": {"user_agent": "pytest"},
            },
        )
        audit_id = entry.id
        db.commit()

    # Verify stored row is redacted (new session to read committed data).
    with Session(test_engine) as db:
        row = db.execute(
            select(AuditLog).where(AuditLog.id == audit_id)
        ).scalar_one()
        assert row.action == "auth.login_success"
        assert row.actor_user_id == user_id
        assert row.after_json is not None
        assert row.after_json["username"] == "owner_test"
        assert row.after_json["password"] == REDACTED_VALUE
        assert row.after_json["session_token"] == REDACTED_VALUE
        assert row.after_json["device"]["user_agent"] == "pytest"
        # Raw secrets must never be stored.
        serialized = str(row.after_json)
        assert raw_password not in serialized
        assert raw_token not in serialized

        # Cleanup only this test's rows inside test DB (allowed test DB; no main DB touch).
        # audit_logs is immutable, so delete will fail; instead cleanup by leaving row.
        # (Test DB is rebuilt by session fixture downgrade/upgrade lifecycle anyway.)
        # We do not attempt to delete audit_logs.


def test_audit_service_normalizes_types_and_keeps_redaction(test_engine) -> None:
    correlation_id = uuid4()
    event_time = datetime(2026, 2, 3, 4, 5, 6, tzinfo=UTC)
    entity_uuid = uuid4()

    with Session(test_engine) as db:
        user_id = _insert_test_user(db, role="owner")
        entry = record_audit_event(
            db,
            actor_type="user",
            actor_user_id=user_id,
            action="auth.session_created",
            entity_type="session",
            entity_id=entity_uuid,
            source_channel="web",
            correlation_id=correlation_id,
            after={
                "occurred_at": event_time,
                "entity_id": entity_uuid,
                "amount": Decimal("99.5000"),
                "status": DummyStatus.ACTIVE,
                "roles": {"owner", "management"},
                "tuple": ("a", "b"),
                "password": "must-not-persist",
            },
        )
        audit_id = entry.id
        db.commit()

    with Session(test_engine) as db:
        row = db.execute(select(AuditLog).where(AuditLog.id == audit_id)).scalar_one()
        assert row.after_json is not None
        assert row.after_json["occurred_at"] == event_time.isoformat()
        assert row.after_json["entity_id"] == str(entity_uuid)
        assert row.after_json["amount"] == "99.5000"
        assert row.after_json["status"] == "active"
        assert row.after_json["roles"] == ["management", "owner"]
        assert row.after_json["tuple"] == ["a", "b"]
        assert row.after_json["password"] == REDACTED_VALUE


def test_audit_service_accepts_user_agent_system_actor_shapes(test_engine) -> None:
    with Session(test_engine) as db:
        user_id = _insert_test_user(db, role="owner")
        agent_id = _insert_test_agent(db)

        user_entry = record_audit_event(
            db,
            actor_type="user",
            actor_user_id=user_id,
            action="auth.login_success",
            entity_type="session",
            source_channel="web",
            correlation_id=uuid4(),
        )
        agent_entry = record_audit_event(
            db,
            actor_type="agent",
            actor_agent_id=agent_id,
            action="agent.run_started",
            entity_type="agent_run",
            source_channel="system",
            correlation_id=uuid4(),
        )
        system_entry = record_audit_event(
            db,
            actor_type="system",
            action="system.cleanup",
            entity_type="session",
            source_channel="system",
            correlation_id=uuid4(),
        )

        assert user_entry.actor_user_id == user_id
        assert user_entry.actor_agent_id is None
        assert agent_entry.actor_agent_id == agent_id
        assert agent_entry.actor_user_id is None
        assert system_entry.actor_user_id is None
        assert system_entry.actor_agent_id is None
        db.rollback()


def test_audit_service_rejects_invalid_actor_payload(test_engine) -> None:
    with Session(test_engine) as db:
        user_id = _insert_test_user(db, role="owner")
        agent_id = _insert_test_agent(db)

        with pytest.raises(ValueError):
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=None,  # invalid for user
                action="auth.login_failed",
                entity_type="session",
                source_channel="web",
                correlation_id=uuid4(),
            )

        with pytest.raises(ValueError):
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=user_id,
                actor_agent_id=agent_id,  # invalid mix
                action="auth.login_failed",
                entity_type="session",
                source_channel="web",
                correlation_id=uuid4(),
            )

        with pytest.raises(ValueError):
            record_audit_event(
                db,
                actor_type="agent",
                actor_agent_id=None,  # invalid for agent
                action="agent.run_started",
                entity_type="agent_run",
                source_channel="system",
                correlation_id=uuid4(),
            )

        with pytest.raises(ValueError):
            record_audit_event(
                db,
                actor_type="system",
                actor_user_id=user_id,  # system must not include actor IDs
                action="system.cleanup",
                entity_type="session",
                source_channel="system",
                correlation_id=uuid4(),
            )
        db.rollback()


def test_audit_service_rejects_invalid_source_channel_and_field_lengths(test_engine) -> None:
    with Session(test_engine) as db:
        user_id = _insert_test_user(db, role="owner")

        with pytest.raises(ValueError, match="Invalid source_channel"):
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=user_id,
                action="auth.login_success",
                entity_type="session",
                source_channel="mobile",
                correlation_id=uuid4(),
            )

        with pytest.raises(ValueError, match="action exceeds maximum length"):
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=user_id,
                action="a" * 81,
                entity_type="session",
                source_channel="web",
                correlation_id=uuid4(),
            )

        with pytest.raises(ValueError, match="entity_type exceeds maximum length"):
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=user_id,
                action="auth.login_success",
                entity_type="e" * 65,
                source_channel="web",
                correlation_id=uuid4(),
            )
        db.rollback()


def test_audit_service_does_not_commit_by_itself(test_engine) -> None:
    correlation_id = uuid4()
    action = f"auth.no_commit_{uuid4().hex[:8]}"
    with Session(test_engine) as db:
        user_id = _insert_test_user(db, role="owner")
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=user_id,
            action=action,
            entity_type="session",
            source_channel="web",
            correlation_id=correlation_id,
        )
        # Intentionally no commit.
        db.rollback()

    with Session(test_engine) as db:
        exists = db.execute(
            select(AuditLog.id).where(AuditLog.action == action)
        ).scalar_one_or_none()
        assert exists is None
