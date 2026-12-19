"""Safety tests for staging bootstrap/seed guard adjustments (no DB connection)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
import scripts.bootstrap_owner_staging as bootstrap  # noqa: E402
import scripts.seed_agents_staging as seed  # noqa: E402


pytestmark = pytest.mark.no_db

NEON_HOST = "ep-example.ap-southeast-1.aws.neon.tech"


def _settings(*, app_env: str, db_name: str, host: str = NEON_HOST, database_url: str | None = None) -> Settings:
    url = database_url if database_url is not None else f"postgresql+psycopg://user:pw@{host}/{db_name}?sslmode=require"
    return Settings(
        APP_ENV=app_env,
        DATABASE_URL=url,
        DB_NAME="should_not_be_used_when_database_url_set",
        DB_HOST="127.0.0.1",
        DB_PORT=5432,
        DB_USER="postgres",
        DB_PASSWORD="local-dev-only",  # pragma: allowlist secret
    )


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_accepts_neondb_when_all_identity_matches(mod) -> None:
    settings = _settings(app_env="staging", db_name="neondb")
    mod._validate_settings(settings, expected_db_name="neondb", expected_host=NEON_HOST)


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_rejects_main_database(mod) -> None:
    settings = _settings(app_env="staging", db_name="myosotis_usa_squad")
    with pytest.raises(SystemExit) as exc:
        mod._validate_settings(settings, expected_db_name="neondb", expected_host=NEON_HOST)
    assert exc.value.code == 2


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_rejects_test_database(mod) -> None:
    settings = _settings(app_env="staging", db_name="myosotis_usa_squad_test")
    with pytest.raises(SystemExit) as exc:
        mod._validate_settings(settings, expected_db_name="neondb", expected_host=NEON_HOST)
    assert exc.value.code == 2


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_rejects_expected_db_mismatch(mod) -> None:
    settings = _settings(app_env="staging", db_name="neondb")
    with pytest.raises(SystemExit) as exc:
        mod._validate_settings(settings, expected_db_name="myosotis_usa_squad_staging", expected_host=NEON_HOST)
    assert exc.value.code == 2


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_rejects_configured_db_name_mismatch_even_if_expected_is_neondb(mod) -> None:
    settings = _settings(app_env="staging", db_name="myosotis_usa_squad_staging")
    with pytest.raises(SystemExit) as exc:
        mod._validate_settings(settings, expected_db_name="neondb", expected_host=NEON_HOST)
    assert exc.value.code == 2


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_rejects_expected_host_mismatch(mod) -> None:
    settings = _settings(app_env="staging", db_name="neondb", host=NEON_HOST)
    with pytest.raises(SystemExit) as exc:
        mod._validate_settings(settings, expected_db_name="neondb", expected_host="wrong-host.neon.tech")
    assert exc.value.code == 2


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_rejects_non_staging_app_env(mod) -> None:
    settings = _settings(app_env="local", db_name="neondb")
    with pytest.raises(SystemExit) as exc:
        mod._validate_settings(settings, expected_db_name="neondb", expected_host=NEON_HOST)
    assert exc.value.code == 2


@pytest.mark.parametrize("mod", [bootstrap, seed])
def test_rejects_empty_database_url(mod) -> None:
    settings = Settings(
        APP_ENV="staging",
        DATABASE_URL="",
        DB_NAME="neondb",
        DB_HOST=NEON_HOST,
        DB_PORT=5432,
        DB_USER="postgres",
        DB_PASSWORD="local-dev-only",  # pragma: allowlist secret
    )
    with pytest.raises(SystemExit) as exc:
        mod._validate_settings(settings, expected_db_name="neondb", expected_host=NEON_HOST)
    assert exc.value.code == 2
