"""Migration lifecycle tests (OPT-IN, isolated DB only).

NOT part of default shared-DB regression suite.
Must NEVER target myosotis_usa_squad_test or myosotis_usa_squad.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

SHARED_TEST_DB = "myosotis_usa_squad_test"
MAIN_DB = "myosotis_usa_squad"
BACKEND_DIR = Path(__file__).resolve().parents[1]


def _require_dedicated_db() -> str:
    db = (os.environ.get("MIGRATION_LIFECYCLE_DB_NAME") or "").strip()
    if not db:
        pytest.skip("MIGRATION_LIFECYCLE_DB_NAME not set; migration lifecycle test is opt-in.")
    if db in {SHARED_TEST_DB, MAIN_DB}:
        raise RuntimeError(
            f"Refusing migration lifecycle on protected/shared DB '{db}'. Use a dedicated disposable DB."
        )
    if "test" not in db:
        raise RuntimeError("Refusing migration lifecycle on non-test-looking DB name.")
    return db


@pytest.mark.migration_lifecycle
def test_alembic_downgrade_and_reupgrade_clean_on_dedicated_db() -> None:
    """Verify migration cleanly downgrades and re-upgrades on a dedicated disposable DB."""
    db_name = _require_dedicated_db()

    # Build config using existing settings but forcing dedicated DB name only.
    os.environ["DB_NAME"] = db_name
    os.environ["DATABASE_URL"] = ""
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    if settings.db_name != db_name:
        raise RuntimeError("Settings did not resolve to requested dedicated migration DB.")
    if settings.db_name in {SHARED_TEST_DB, MAIN_DB}:
        raise RuntimeError("Refusing to run on shared/main DB.")

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))

    engine = create_engine(settings.build_database_url(), pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            current = conn.execute(text("SELECT current_database()")).scalar_one()
        if current != db_name or current in {SHARED_TEST_DB, MAIN_DB}:
            raise RuntimeError(f"Connected to unexpected DB '{current}'.")
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        with engine.connect() as conn:
            current = conn.execute(text("SELECT current_database()")).scalar_one()
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        assert current == db_name
        assert rev
    finally:
        engine.dispose()
