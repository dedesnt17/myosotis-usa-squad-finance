"""P0-3C production DB config hardening tests (no DB connection)."""

from __future__ import annotations

import pytest

from app.core.config import Settings


def _settings(**kwargs) -> Settings:
    # Disable .env file loading to keep tests isolated and avoid reading secrets.
    base = {
        "app_env": "local",
        "database_url": "",
        "db_host": "localhost",
        "db_port": 5432,
        "db_name": "myosotis_usa_squad",
        "db_user": "postgres",
        "db_password": "",
        "db_sslmode": "",
    }
    base.update(kwargs)
    return Settings(_env_file=None, **base)


def test_production_requires_database_url():
    s = _settings(app_env="production", database_url="", db_sslmode="require")
    with pytest.raises(ValueError) as exc:
        s.build_database_url()
    assert "DATABASE_URL is required" in str(exc.value)


def test_production_rejects_missing_sslmode():
    s = _settings(
        app_env="production",
        database_url="postgresql+psycopg://user:pass@db.example.com:5432/appdb",
        db_sslmode="",
    )
    with pytest.raises(ValueError) as exc:
        s.build_database_url()
    assert "DB_SSLMODE must be 'require'" in str(exc.value)


def test_production_rejects_disabled_sslmode():
    s = _settings(
        app_env="production",
        database_url="postgresql+psycopg://user:pass@db.example.com:5432/appdb?sslmode=disable",
        db_sslmode="disable",
    )
    with pytest.raises(ValueError) as exc:
        s.build_database_url()
    assert "DB_SSLMODE must be 'require'" in str(exc.value)


def test_production_rejects_wrong_driver():
    s = _settings(
        app_env="production",
        database_url="postgresql+psycopg2://user:pass@db.example.com:5432/appdb",
        db_sslmode="require",
    )
    with pytest.raises(ValueError) as exc:
        s.build_database_url()
    assert "postgresql+psycopg" in str(exc.value)


def test_production_accepts_psycopg3_url_and_enforces_ssl():
    s = _settings(
        app_env="production",
        database_url="postgresql://user:pass@db.example.com:5432/appdb?connect_timeout=10",
        db_sslmode="require",
    )
    url = s.build_database_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "db.example.com"
    assert url.database == "appdb"
    assert url.query.get("sslmode") == "require"
    # preserve other query params
    assert url.query.get("connect_timeout") == "10"


def test_production_does_not_fallback_to_db_star():
    s = _settings(
        app_env="production",
        database_url="",
        db_host="localhost",
        db_name="myosotis_usa_squad",
        db_user="postgres",
        db_password="secret",
        db_sslmode="require",
    )
    with pytest.raises(ValueError) as exc:
        s.build_database_url()
    msg = str(exc.value)
    assert "DATABASE_URL is required" in msg
    assert "localhost" not in msg


def test_non_production_fallback_db_star_preserved():
    s = _settings(
        app_env="local",
        database_url="",
        db_host="localhost",
        db_port=5432,
        db_name="myosotis_usa_squad",
        db_user="postgres",
        db_password="pw",
        db_sslmode="",
    )
    url = s.build_database_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.host == "localhost"
    assert url.database == "myosotis_usa_squad"


def test_non_production_database_url_still_works():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@neon.example.com:5432/neondb",
        db_sslmode="require",
    )
    url = s.build_database_url()
    assert url.drivername == "postgresql+psycopg"
    assert url.query.get("sslmode") == "require"
