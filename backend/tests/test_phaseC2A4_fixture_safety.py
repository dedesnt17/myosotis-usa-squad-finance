from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import text


def _conftest():
    path = Path(__file__).resolve().parent / "conftest.py"
    spec = importlib.util.spec_from_file_location("tests_conftest_under_test", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_db_identity_guard_rejects_main_and_unknown():
    c = _conftest()
    with pytest.raises(RuntimeError):
        c._assert_safe_test_target(c.MAIN_DB_NAME)
    with pytest.raises(RuntimeError):
        c._assert_safe_test_target("some_other_db")
    c._assert_safe_test_target(c.TEST_DB_NAME)


def test_shared_db_revision_is_head(test_engine, test_alembic_config):
    c = _conftest()
    head = c._expected_alembic_head(test_alembic_config)
    with test_engine.connect() as conn:
        rev = c._current_alembic_revision(conn)
        db = conn.execute(text("SELECT current_database()")).scalar_one()
    assert db == "myosotis_usa_squad_test"
    assert rev == head


def test_per_test_cleanup_is_isolated(test_engine):
    # This test creates data; _clean_test_db autouse should have cleaned before it.
    with test_engine.begin() as conn:
        count = conn.execute(text("SELECT count(*) FROM users")).scalar_one()
        assert count == 0
        conn.execute(text("""
            INSERT INTO users (id, username, password_hash, display_name, role, is_active)
            VALUES (gen_random_uuid(), 'tmp_cleanup', 'x', 'tmp', 'management', true)
        """))
        count2 = conn.execute(text("SELECT count(*) FROM users")).scalar_one()
        assert count2 == 1


def test_per_test_cleanup_was_applied_after_previous_test(test_engine):
    # If previous test inserted a row, this should not see it.
    with test_engine.connect() as conn:
        count = conn.execute(text("SELECT count(*) FROM users")).scalar_one()
    assert count == 0


def test_migration_lifecycle_rejects_shared_db(monkeypatch):
    # import by path to avoid package issues
    path = Path(__file__).resolve().parent / "test_migration_lifecycle.py"
    spec = importlib.util.spec_from_file_location("test_migration_lifecycle_mod", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)

    monkeypatch.setenv("MIGRATION_LIFECYCLE_DB_NAME", mod.SHARED_TEST_DB)
    with pytest.raises(RuntimeError):
        mod._require_dedicated_db()
    monkeypatch.setenv("MIGRATION_LIFECYCLE_DB_NAME", mod.MAIN_DB)
    with pytest.raises(RuntimeError):
        mod._require_dedicated_db()
    monkeypatch.delenv("MIGRATION_LIFECYCLE_DB_NAME", raising=False)
    with pytest.raises(pytest.skip.Exception):
        mod._require_dedicated_db()


def test_concurrent_session_lock_fails_safely(test_engine):
    # test_engine fixture already holds the advisory lock in this session.
    c = _conftest()
    with pytest.raises(RuntimeError) as exc:
        c._acquire_test_db_lock(test_engine)
    assert "another pytest session" in str(exc.value).lower()
