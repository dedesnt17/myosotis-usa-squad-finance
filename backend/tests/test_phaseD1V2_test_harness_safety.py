"""Focused safety tests for disposable/shared test DB harness guards.

These tests MUST NOT connect to real project databases.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.no_db

from tests.db_safety import (
    PROTECTED_DB_NAMES,
    DbSafetyError,
    assert_not_protected_db_name,
    require_disposable_test_config,
    resolve_test_mode,
    validate_disposable_database_url,
    verify_connected_database,
)


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one(self):
        return self._value


class _FakeConn:
    def __init__(self, current_db):
        self.current_db = current_db
        self.executed = []

    def execute(self, stmt, *args, **kwargs):
        self.executed.append(str(stmt))
        return _ScalarResult(self.current_db)


def test_resolve_mode_defaults_to_shared_when_clean():
    assert resolve_test_mode({}) == "shared"


def test_resolve_mode_rejects_ambiguous_disposable_env_without_mode():
    with pytest.raises(DbSafetyError):
        resolve_test_mode({"MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS": "1"})


def test_require_disposable_config_fails_when_mode_disabled():
    with pytest.raises(DbSafetyError):
        require_disposable_test_config({"MYOSOTIS_TEST_MODE": "shared"})


def test_require_disposable_config_fails_when_url_missing():
    with pytest.raises(DbSafetyError):
        require_disposable_test_config({"MYOSOTIS_TEST_MODE": "disposable", "MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS": "1"})


def test_require_disposable_config_fails_when_allow_flag_missing():
    with pytest.raises(DbSafetyError):
        require_disposable_test_config({
            "MYOSOTIS_TEST_MODE": "disposable",
            "MYOSOTIS_DISPOSABLE_DATABASE_URL": "postgresql+psycopg://postgres:pw@localhost:5432/myosotis_usa_squad_d1v_disposable",
        })


def test_rejects_protected_db_names():
    for name in PROTECTED_DB_NAMES:
        with pytest.raises(DbSafetyError):
            assert_not_protected_db_name(name, context="test")
        with pytest.raises(DbSafetyError):
            validate_disposable_database_url(f"postgresql+psycopg://postgres:pw@localhost:5432/{name}")


def test_rejects_missing_or_invalid_url():
    with pytest.raises(DbSafetyError):
        validate_disposable_database_url(None)
    with pytest.raises(DbSafetyError):
        validate_disposable_database_url("not-a-url")


def test_rejects_missing_db_name_or_non_local_host_or_missing_user():
    with pytest.raises(DbSafetyError):
        validate_disposable_database_url("postgresql+psycopg://postgres:pw@localhost:5432")
    with pytest.raises(DbSafetyError):
        validate_disposable_database_url("postgresql+psycopg://postgres:pw@example.com:5432/myosotis_usa_squad_d1v_disposable")
    with pytest.raises(DbSafetyError):
        validate_disposable_database_url("postgresql+psycopg://localhost:5432/myosotis_usa_squad_d1v_disposable")


def test_rejects_name_without_disposable_token():
    with pytest.raises(DbSafetyError):
        validate_disposable_database_url("postgresql+psycopg://postgres:pw@localhost:5432/myosotis_random_db")


def test_accepts_safe_disposable_identity():
    target = validate_disposable_database_url(
        "postgresql+psycopg://postgres:pw@localhost:5432/myosotis_usa_squad_d1v_disposable"
    )
    assert target.database_name == "myosotis_usa_squad_d1v_disposable"
    assert target.host == "localhost"
    assert target.safe_summary()["database"] == "myosotis_usa_squad_d1v_disposable"
    assert "password" not in str(target.safe_summary()).lower()


def test_verify_connected_database_rejects_mismatch_and_protected():
    with pytest.raises(DbSafetyError):
        verify_connected_database(_FakeConn("myosotis_usa_squad_test"), expected_db_name="myosotis_usa_squad_d1v_disposable", context="cleanup")
    with pytest.raises(DbSafetyError):
        verify_connected_database(_FakeConn("myosotis_usa_squad"), expected_db_name="myosotis_usa_squad_d1v_disposable", context="cleanup")
    with pytest.raises(DbSafetyError):
        verify_connected_database(_FakeConn("other_db"), expected_db_name="myosotis_usa_squad_d1v_disposable", context="cleanup")


def test_verify_connected_database_accepts_exact_match():
    conn = _FakeConn("myosotis_usa_squad_d1v_disposable")
    actual = verify_connected_database(conn, expected_db_name="myosotis_usa_squad_d1v_disposable", context="cleanup")
    assert actual == "myosotis_usa_squad_d1v_disposable"
    assert len(conn.executed) == 1
