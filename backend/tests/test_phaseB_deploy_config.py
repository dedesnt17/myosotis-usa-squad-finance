from __future__ import annotations

import os

import pytest

from app.core.config import Settings


def _settings(**env):
    old = {k: os.environ.get(k) for k in env}
    try:
        for k, v in env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        return Settings()
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def test_build_database_url_prefers_database_url_and_normalizes_driver():
    s = _settings(
        DATABASE_URL="postgres://user:pass@ep-example.neon.tech:5432/mydb?sslmode=require",
        DB_SSLMODE="",
        DB_NAME="should_not_be_used",
    )
    url = s.build_database_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "ep-example.neon.tech"
    assert url.port == 5432
    assert url.database == "mydb"
    assert url.username == "user"
    assert (url.query or {}).get("sslmode") == "require"


def test_build_database_url_applies_sslmode_for_discrete_config():
    s = _settings(
        DATABASE_URL="",
        DB_HOST="localhost",
        DB_PORT="5432",
        DB_NAME="mydb",
        DB_USER="postgres",
        DB_PASSWORD="secret",
        DB_SSLMODE="require",
    )
    url = s.build_database_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "localhost"
    assert url.database == "mydb"
    assert (url.query or {}).get("sslmode") == "require"


def test_build_database_url_rejects_malformed_database_url_without_leaking_credentials():
    s = _settings(DATABASE_URL="not-a-url://user:supersecret@host/db")
    with pytest.raises(ValueError) as exc:
        s.build_database_url()
    msg = str(exc.value)
    assert "supersecret" not in msg
    assert "not-a-url" not in msg.lower() or "Invalid DATABASE_URL configuration." == msg


def test_build_database_url_rejects_unsupported_driver():
    s = _settings(DATABASE_URL="mysql://user:pass@host/db")
    with pytest.raises(ValueError) as exc:
        s.build_database_url()
    assert "supersecret" not in str(exc.value).lower()
    assert "driver" in str(exc.value).lower() or "invalid" in str(exc.value).lower()


def test_pool_defaults_are_conservative():
    s = _settings(DATABASE_URL="", DB_SSLMODE="")
    assert s.db_pool_size == 2
    assert s.db_max_overflow == 0
    assert s.db_pool_timeout_seconds == 30
