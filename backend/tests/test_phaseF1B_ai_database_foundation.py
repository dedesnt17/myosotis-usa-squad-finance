from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.ai_budget_policy import AI_BUDGET_POLICY
from app.models.ai import AIConversation, AIMessage, AIUsageEvent
from app.models.identity import User


def _make_user(db: Session, *, username: str = "owner_ai_f1b", role: str = "owner") -> User:
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        return existing
    if role == "management":
        mgmt = db.execute(select(User).where(User.role == "management", User.is_active.is_(True))).scalar_one_or_none()
        if mgmt:
            return mgmt
    # F2-B2 invariant: only one active owner allowed.
    if role == "owner":
        existing_owner = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one_or_none()
        if existing_owner is not None:
            existing_owner.username = username
            existing_owner.display_name = username
            existing_owner.is_active = True
            db.add(existing_owner)
            db.commit()
            db.refresh(existing_owner)
            return existing_owner
    user = User(
        username=username,
        password_hash="x",  # not used for auth in this test
        display_name=username,
        role=role,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_ai_tables_exist_on_test_db(db_conn: psycopg.Connection):
    with db_conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name
            FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name IN ('ai_conversations', 'ai_messages', 'ai_usage_events')
            ORDER BY table_name
            """
        )
        names = [r[0] for r in cur.fetchall()]
    assert names == ["ai_conversations", "ai_messages", "ai_usage_events"]


def test_conversation_message_usage_relationship_and_ownership(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_f1b_rel", role="owner")
        other = _make_user(db, username="mgmt_f1b_rel", role="management")

        conv_owner = AIConversation(user_id=owner.id, agent_key="char", title="Char chat", status="active")
        conv_other = AIConversation(user_id=other.id, agent_key="char", title="Other", status="active")
        db.add_all([conv_owner, conv_other])
        db.commit()
        db.refresh(conv_owner)
        db.refresh(conv_other)

        msg = AIMessage(
            conversation_id=conv_owner.id,
            role="user",
            content="Halo Char",
            provider=None,
            model=None,
            correlation_id=uuid4(),
        )
        usage = AIUsageEvent(
            user_id=owner.id,
            conversation_id=conv_owner.id,
            agent_key="char",
            provider="openrouter",
            model="openai/gpt-4o-mini",
            input_tokens=10,
            output_tokens=20,
            total_tokens=30,
            estimated_cost_idr=None,
            pricing_source=None,
            request_status="success",
            correlation_id=uuid4(),
        )
        db.add_all([msg, usage])
        db.commit()

        owner_rows = db.execute(select(AIConversation).where(AIConversation.user_id == owner.id)).scalars().all()
        other_rows = db.execute(select(AIConversation).where(AIConversation.user_id == other.id)).scalars().all()
        assert {c.id for c in owner_rows} == {conv_owner.id}
        assert {c.id for c in other_rows} == {conv_other.id}

        # agent isolation query shape
        owner_char = db.execute(
            select(AIConversation).where(
                AIConversation.user_id == owner.id,
                AIConversation.agent_key == "char",
            )
        ).scalars().all()
        assert len(owner_char) == 1

        msgs = db.execute(select(AIMessage).where(AIMessage.conversation_id == conv_owner.id)).scalars().all()
        assert len(msgs) == 1
        assert msgs[0].content == "Halo Char"


def test_usage_events_are_append_only(db_conn: psycopg.Connection):
    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (username, password_hash, display_name, role, is_active)
            VALUES ('owner_f1b_append', 'x', 'owner_f1b_append', 'owner', TRUE)
            RETURNING id
            """
        )
        user_id = cur.fetchone()[0]
        cur.execute(
            """
            INSERT INTO ai_usage_events (
                user_id, conversation_id, agent_key, provider, model,
                input_tokens, output_tokens, total_tokens, estimated_cost_idr,
                pricing_source, request_status, correlation_id
            ) VALUES (%s, NULL, 'char', 'openrouter', 'openai/gpt-4o-mini', 1, 2, 3, NULL, NULL, 'success', %s)
            RETURNING id
            """,
            (user_id, uuid4()),
        )
        usage_id = cur.fetchone()[0]
        db_conn.commit()

        with pytest.raises(Exception) as exc_update:
            cur.execute("UPDATE ai_usage_events SET total_tokens = 999 WHERE id = %s", (usage_id,))
        db_conn.rollback()
        assert "append-only" in str(exc_update.value).lower()

        with pytest.raises(Exception) as exc_delete:
            cur.execute("DELETE FROM ai_usage_events WHERE id = %s", (usage_id,))
        db_conn.rollback()
        assert "append-only" in str(exc_delete.value).lower()

        cur.execute("SELECT total_tokens FROM ai_usage_events WHERE id = %s", (usage_id,))
        assert cur.fetchone()[0] == 3


def test_foreign_key_integrity_and_agent_role_checks(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_f1b_fk", role="owner")

        bad_conv = AIConversation(user_id=uuid4(), agent_key="char", title="bad", status="active")
        db.add(bad_conv)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        bad_agent = AIConversation(user_id=owner.id, agent_key="unknown", title="bad", status="active")
        db.add(bad_agent)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        conv = AIConversation(user_id=owner.id, agent_key="ran", title="ok", status="active")
        db.add(conv)
        db.commit()
        db.refresh(conv)

        bad_msg = AIMessage(conversation_id=conv.id, role="tool", content="x", correlation_id=uuid4())
        db.add(bad_msg)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        bad_usage = AIUsageEvent(
            user_id=owner.id,
            conversation_id=conv.id,
            agent_key="ran",
            provider="openrouter",
            model="m",
            input_tokens=-1,
            output_tokens=0,
            total_tokens=0,
            request_status="success",
            correlation_id=uuid4(),
        )
        db.add(bad_usage)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_budget_policy_constants_owner_approved():
    assert AI_BUDGET_POLICY.currency == "IDR"
    assert AI_BUDGET_POLICY.monthly_budget_idr == 100_000
    assert AI_BUDGET_POLICY.internal_hard_cap_idr == 80_000
    assert AI_BUDGET_POLICY.reserve_idr == 20_000
    assert AI_BUDGET_POLICY.warning_1_idr == 50_000
    assert AI_BUDGET_POLICY.warning_2_idr == 70_000
    assert AI_BUDGET_POLICY.scope == "global_workspace"


def test_no_secret_columns_in_ai_tables(db_conn: psycopg.Connection):
    with db_conn.cursor() as cur:
        cur.execute(
            """
            SELECT table_name, column_name
            FROM information_schema.columns
            WHERE table_schema='public'
              AND table_name IN ('ai_conversations','ai_messages','ai_usage_events')
            ORDER BY table_name, ordinal_position
            """
        )
        cols = [(r[0], r[1]) for r in cur.fetchall()]
    # Secret-bearing columns must not exist. Token *counts* (input_tokens etc.) are allowed.
    forbidden_exact = {
        "api_key",
        "openrouter_api_key",
        "password",
        "password_hash",
        "secret",
        "authorization",
        "cookie",
        "session_token",
        "refresh_token",
        "access_token",
        "bearer_token",
        "csrf_token",
    }
    for table, col in cols:
        lowered = col.lower()
        assert lowered not in forbidden_exact, (table, col)
        assert "api_key" not in lowered and "secret" not in lowered and "password" not in lowered, (table, col)
