"""Phase 1 database integration tests (run ONLY against myosotis_usa_squad_test)."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest
from sqlalchemy.engine import Engine


def _insert_test_user(
    conn: psycopg.Connection,
    *,
    username: str,
    role: str = "owner",
    is_active: bool = True,
) -> str:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO users (username, password_hash, display_name, role, is_active)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id::text
            """,
            (
                username,
                "$test-placeholder-hash-not-real-credential$",
                f"Test {username}",
                role,
                is_active,
            ),
        )
        row = cur.fetchone()
        assert row is not None
        return row[0]


def test_it_p1_01_audit_logs_immutable(db_conn: psycopg.Connection) -> None:
    """Verify audit_logs rejects UPDATE and DELETE via PostgreSQL trigger."""
    user_id = _insert_test_user(db_conn, username=f"owner_{uuid4().hex[:8]}")
    corr_id = str(uuid4())

    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO audit_logs (
                actor_type, actor_user_id, actor_agent_id,
                action, entity_type, entity_id,
                source_channel, correlation_id
            )
            VALUES ('user', %s, NULL, 'test.created', 'users', %s, 'web', %s)
            RETURNING id::text
            """,
            (user_id, user_id, corr_id),
        )
        audit_id = cur.fetchone()[0]

        cur.execute("SAVEPOINT sp_update")
        with pytest.raises(psycopg.DatabaseError) as upd_exc:
            cur.execute(
                "UPDATE audit_logs SET action = 'tampered' WHERE id = %s",
                (audit_id,),
            )
        assert upd_exc.value.sqlstate == "55000"
        cur.execute("ROLLBACK TO SAVEPOINT sp_update")

        cur.execute("SAVEPOINT sp_delete")
        with pytest.raises(psycopg.DatabaseError) as del_exc:
            cur.execute("DELETE FROM audit_logs WHERE id = %s", (audit_id,))
        assert del_exc.value.sqlstate == "55000"
        cur.execute("ROLLBACK TO SAVEPOINT sp_delete")


def test_it_p1_02_role_session_agent_and_actor_constraints(
    db_conn: psycopg.Connection,
) -> None:
    """Verify Phase 1 CHECK and partial unique constraints."""
    with db_conn.cursor() as cur:
        # 1. Invalid user role rejected
        cur.execute("SAVEPOINT sp_role")
        with pytest.raises(psycopg.errors.CheckViolation):
            _insert_test_user(
                db_conn, username=f"bad_{uuid4().hex[:8]}", role="admin"
            )
        cur.execute("ROLLBACK TO SAVEPOINT sp_role")

        # 2. Multiple active management accounts are allowed (F2-B2 / migration 0005).
        _insert_test_user(
            db_conn,
            username=f"mgmt_active_{uuid4().hex[:8]}",
            role="management",
            is_active=True,
        )
        _insert_test_user(
            db_conn,
            username=f"mgmt_active2_{uuid4().hex[:8]}",
            role="management",
            is_active=True,
        )

        # Inactive management account is also allowed.
        _insert_test_user(
            db_conn,
            username=f"mgmt_inactive_{uuid4().hex[:8]}",
            role="management",
            is_active=False,
        )

        # 2b. Only one active owner account allowed (F2-B2 / migration 0005).
        owner_id = _insert_test_user(
            db_conn,
            username=f"owner_active_{uuid4().hex[:8]}",
            role="owner",
            is_active=True,
        )
        cur.execute("SAVEPOINT sp_owner_dup")
        with pytest.raises(psycopg.errors.UniqueViolation):
            _insert_test_user(
                db_conn,
                username=f"owner_dup_{uuid4().hex[:8]}",
                role="owner",
                is_active=True,
            )
        cur.execute("ROLLBACK TO SAVEPOINT sp_owner_dup")

        # 3. Session expires_at must be greater than created_at
        # (reuse the existing active owner; 0005 allows only one active owner)
        now = datetime.now(UTC)
        cur.execute("SAVEPOINT sp_sess")
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO sessions (user_id, session_token_hash, created_at, expires_at)
                VALUES (%s, %s, %s, %s)
                """,
                (owner_id, uuid4().hex, now, now - timedelta(minutes=5)),
            )
        cur.execute("ROLLBACK TO SAVEPOINT sp_sess")

        # 4. Agent key and access_scope checks
        cur.execute("SAVEPOINT sp_agent_key")
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO agents (key, display_name, role_description, access_scope)
                VALUES ('unknown', 'Unknown', 'Invalid', 'finance_readonly')
                """
            )
        cur.execute("ROLLBACK TO SAVEPOINT sp_agent_key")

        # 5. Audit actor consistency check
        cur.execute("SAVEPOINT sp_audit_actor")
        with pytest.raises(psycopg.errors.CheckViolation):
            cur.execute(
                """
                INSERT INTO audit_logs (
                    actor_type, actor_user_id, actor_agent_id,
                    action, entity_type, source_channel, correlation_id
                )
                VALUES ('user', NULL, NULL, 'invalid.actor', 'users', 'web', %s)
                """,
                (str(uuid4()),),
            )
        cur.execute("ROLLBACK TO SAVEPOINT sp_audit_actor")


def test_it_p1_03_on_delete_restrict_protects_referenced_users(
    db_conn: psycopg.Connection,
) -> None:
    """Verify ON DELETE RESTRICT blocks deleting users referenced by audit_logs/system_settings."""
    owner_id = _insert_test_user(db_conn, username=f"hist_{uuid4().hex[:8]}")
    with db_conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO system_settings (setting_key, setting_value_json, updated_by_user_id)
            VALUES (%s, '{"enabled": false}'::jsonb, %s)
            """,
            (f"test_key_{uuid4().hex[:8]}", owner_id),
        )

        cur.execute("SAVEPOINT sp_del_user")
        with pytest.raises(psycopg.errors.RestrictViolation):
            cur.execute("DELETE FROM users WHERE id = %s", (owner_id,))
        cur.execute("ROLLBACK TO SAVEPOINT sp_del_user")
