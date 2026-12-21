"""P0-4A cross-environment DB identity guard tests (no DB)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = BACKEND_DIR / "scripts"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from app.core.config import Settings
from production_db_safety import (
    APPROVED_PRODUCTION_DB_NAME,
    APPROVED_PRODUCTION_HOST,
    APPROVED_STAGING_HOST,
    require_database_url_configured,
    validate_app_env,
    validate_expected_identity,
    validate_runtime_target,
)
import bootstrap_owner_staging
import seed_agents_staging


def _settings(**kwargs) -> Settings:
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


def test_production_accepts_approved_host_and_neondb():
    ident = validate_expected_identity(
        expected_db_name=APPROVED_PRODUCTION_DB_NAME,
        expected_host=APPROVED_PRODUCTION_HOST,
    )
    validate_runtime_target(
        configured_db_name=APPROVED_PRODUCTION_DB_NAME,
        configured_host=APPROVED_PRODUCTION_HOST,
        configured_port=5432,
        expected=ident,
    )


def test_production_rejects_staging_host_even_with_neondb():
    with pytest.raises(SystemExit):
        validate_expected_identity(
            expected_db_name="neondb",
            expected_host=APPROVED_STAGING_HOST,
        )


def test_production_rejects_unknown_host():
    with pytest.raises(SystemExit):
        validate_expected_identity(
            expected_db_name="neondb",
            expected_host="ep-unknown-host.example.neon.tech",
        )


def test_production_rejects_database_other_than_expected():
    with pytest.raises(SystemExit):
        validate_expected_identity(
            expected_db_name="some_other_db",
            expected_host=APPROVED_PRODUCTION_HOST,
        )


def test_production_rejects_expected_host_not_in_allowlist():
    with pytest.raises(SystemExit):
        validate_expected_identity(
            expected_db_name="neondb",
            expected_host="ep-random.ap-southeast-1.aws.neon.tech",
        )


def test_production_requires_database_url():
    with pytest.raises(SystemExit):
        require_database_url_configured("")


def test_production_requires_app_env_production():
    with pytest.raises(SystemExit):
        validate_app_env("staging")


def test_production_rejects_ssl_not_required_by_config():
    # DB hardening is in config.build_database_url(); ensure production rejects non-require.
    s = _settings(
        app_env="production",
        database_url="postgresql+psycopg://user:pass@ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech:5432/neondb",
        db_sslmode="disable",
    )
    with pytest.raises(ValueError):
        s.build_database_url()


def test_staging_accepts_staging_host_and_neondb_bootstrap():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:5432/neondb",
        db_sslmode="require",
    )
    bootstrap_owner_staging._validate_settings(
        s,
        expected_db_name="neondb",
        expected_host=APPROVED_STAGING_HOST,
    )


def test_staging_accepts_staging_host_and_neondb_seed():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:5432/neondb",
        db_sslmode="require",
    )
    seed_agents_staging._validate_settings(
        s,
        expected_db_name="neondb",
        expected_host=APPROVED_STAGING_HOST,
    )


def test_staging_rejects_production_host_bootstrap():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech:5432/neondb",
        db_sslmode="require",
    )
    with pytest.raises(SystemExit):
        bootstrap_owner_staging._validate_settings(
            s,
            expected_db_name="neondb",
            expected_host=APPROVED_PRODUCTION_HOST,
        )


def test_staging_rejects_production_host_seed():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech:5432/neondb",
        db_sslmode="require",
    )
    with pytest.raises(SystemExit):
        seed_agents_staging._validate_settings(
            s,
            expected_db_name="neondb",
            expected_host=APPROVED_PRODUCTION_HOST,
        )


def test_staging_rejects_unknown_host():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@ep-unknown.ap-southeast-1.aws.neon.tech:5432/neondb",
        db_sslmode="require",
    )
    with pytest.raises(SystemExit):
        bootstrap_owner_staging._validate_settings(
            s,
            expected_db_name="neondb",
            expected_host="ep-unknown.ap-southeast-1.aws.neon.tech",
        )


def test_staging_rejects_database_other_than_expected():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:5432/otherdb",
        db_sslmode="require",
    )
    with pytest.raises(SystemExit):
        seed_agents_staging._validate_settings(
            s,
            expected_db_name="otherdb",
            expected_host=APPROVED_STAGING_HOST,
        )


def test_staging_requires_expected_host_bootstrap():
    s = _settings(
        app_env="staging",
        database_url="postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:5432/neondb",
        db_sslmode="require",
    )
    with pytest.raises(SystemExit):
        bootstrap_owner_staging._validate_settings(s, expected_db_name="neondb", expected_host="")


def test_neondb_not_rejected_when_production_host_is_valid():
    # Regression: db name alone must not cause rejection.
    ident = validate_expected_identity(expected_db_name="neondb", expected_host=APPROVED_PRODUCTION_HOST)
    assert ident.db_name == "neondb"
    assert ident.host == APPROVED_PRODUCTION_HOST

def test_production_runtime_target_rejects_staging_host_config():
    ident = validate_expected_identity(expected_db_name='neondb', expected_host=APPROVED_PRODUCTION_HOST)
    with pytest.raises(SystemExit):
        validate_runtime_target(
            configured_db_name='neondb',
            configured_host=APPROVED_STAGING_HOST,
            configured_port=5432,
            expected=ident,
        )


def test_production_runtime_target_rejects_unknown_host_config():
    ident = validate_expected_identity(expected_db_name='neondb', expected_host=APPROVED_PRODUCTION_HOST)
    with pytest.raises(SystemExit):
        validate_runtime_target(
            configured_db_name='neondb',
            configured_host='ep-unknown.example.neon.tech',
            configured_port=5432,
            expected=ident,
        )


def test_staging_seed_rejects_production_host_config_mismatch():
    s = _settings(
        app_env='staging',
        database_url='postgresql://user:pass@ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech:5432/neondb',
        db_sslmode='require',
    )
    with pytest.raises(SystemExit):
        seed_agents_staging._validate_settings(
            s,
            expected_db_name='neondb',
            expected_host=APPROVED_STAGING_HOST,
        )

def test_production_rejects_port_other_than_5432():
    ident = validate_expected_identity(expected_db_name='neondb', expected_host=APPROVED_PRODUCTION_HOST)
    with pytest.raises(SystemExit):
        validate_runtime_target(
            configured_db_name='neondb',
            configured_host=APPROVED_PRODUCTION_HOST,
            configured_port=6543,
            expected=ident,
        )


def test_production_accepts_omitted_port_as_5432_default():
    ident = validate_expected_identity(expected_db_name='neondb', expected_host=APPROVED_PRODUCTION_HOST)
    validate_runtime_target(
        configured_db_name='neondb',
        configured_host=APPROVED_PRODUCTION_HOST,
        configured_port=None,
        expected=ident,
    )


def test_staging_accepts_port_5432_bootstrap():
    s = _settings(
        app_env='staging',
        database_url='postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:5432/neondb',
        db_sslmode='require',
    )
    bootstrap_owner_staging._validate_settings(s, expected_db_name='neondb', expected_host=APPROVED_STAGING_HOST)


def test_staging_rejects_port_other_than_5432_bootstrap():
    s = _settings(
        app_env='staging',
        database_url='postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:6543/neondb',
        db_sslmode='require',
    )
    with pytest.raises(SystemExit):
        bootstrap_owner_staging._validate_settings(s, expected_db_name='neondb', expected_host=APPROVED_STAGING_HOST)


def test_staging_rejects_port_other_than_5432_seed():
    s = _settings(
        app_env='staging',
        database_url='postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:6543/neondb',
        db_sslmode='require',
    )
    with pytest.raises(SystemExit):
        seed_agents_staging._validate_settings(s, expected_db_name='neondb', expected_host=APPROVED_STAGING_HOST)


def test_uppercase_hostname_rejected_production():
    with pytest.raises(SystemExit):
        validate_expected_identity(expected_db_name='neondb', expected_host=APPROVED_PRODUCTION_HOST.upper())


def test_trailing_dot_hostname_rejected_production():
    with pytest.raises(SystemExit):
        validate_expected_identity(expected_db_name='neondb', expected_host=APPROVED_PRODUCTION_HOST + '.')


def test_malformed_hostname_rejected_production():
    with pytest.raises(SystemExit):
        validate_expected_identity(expected_db_name='neondb', expected_host='ep-dawn-mountain-bi8yj7qt..aws.neon.tech')


def test_userinfo_like_hostname_rejected_production():
    # SQLAlchemy may parse odd authority forms; guard must reject non-canonical/non-allowlisted host strings.
    with pytest.raises(SystemExit):
        validate_expected_identity(
            expected_db_name='neondb',
            expected_host='ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech@evil.com',
        )


def test_uppercase_hostname_rejected_staging():
    s = _settings(
        app_env='staging',
        database_url='postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:5432/neondb',
        db_sslmode='require',
    )
    with pytest.raises(SystemExit):
        bootstrap_owner_staging._validate_settings(s, expected_db_name='neondb', expected_host=APPROVED_STAGING_HOST.upper())


def test_trailing_dot_hostname_rejected_staging():
    s = _settings(
        app_env='staging',
        database_url='postgresql://user:pass@ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech:5432/neondb',
        db_sslmode='require',
    )
    with pytest.raises(SystemExit):
        seed_agents_staging._validate_settings(s, expected_db_name='neondb', expected_host=APPROVED_STAGING_HOST + '.')
