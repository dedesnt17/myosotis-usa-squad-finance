"""Pytest fixtures with strict DB safety.

Modes:
- shared (default): legacy local harness bound to myosotis_usa_squad_test ONLY.
- disposable: explicit opt-in harness for a separately verified disposable DB.

Safety is fail-closed. Protected DBs are always denied for destructive operations.
"""

from __future__ import annotations

from collections.abc import Generator
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from tests.db_safety import (
    PROTECTED_DB_NAMES,
    SHARED_TEST_DB_NAME,
    DbSafetyError,
    assert_not_protected_db_name,
    require_disposable_test_config,
    resolve_test_mode,
    verify_connected_database,
)

MAIN_DB_NAME = "myosotis_usa_squad"
BACKEND_DIR = Path(__file__).resolve().parents[1]
# Advisory lock key for pytest sessions on the shared test DB.
PYTEST_DB_LOCK_KEY = 810082


def _assert_safe_shared_test_target(db_name: str) -> None:
    if db_name == MAIN_DB_NAME or db_name != SHARED_TEST_DB_NAME:
        raise DbSafetyError(
            f"Safety abort: refusing to run shared tests against database '{db_name}'. "
            f"Expected '{SHARED_TEST_DB_NAME}'."
        )


def _expected_alembic_head(test_alembic_config: Config) -> str:
    script = ScriptDirectory.from_config(test_alembic_config)
    heads = script.get_heads()
    if len(heads) != 1:
        raise RuntimeError(f"Safety abort: expected exactly 1 Alembic head, found {heads}.")
    return heads[0]


def _current_alembic_revision(conn) -> str | None:
    has_table = conn.execute(text("SELECT to_regclass('public.alembic_version') IS NOT NULL")).scalar_one()
    if not has_table:
        return None
    rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
    if not rows:
        return None
    if len(rows) > 1:
        raise RuntimeError("Safety abort: multiple alembic_version rows found.")
    return str(rows[0][0])


def _public_tables(conn) -> list[str]:
    rows = conn.execute(
        text(
            """
        SELECT tablename FROM pg_tables
        WHERE schemaname = 'public'
        ORDER BY tablename
        """
        )
    ).fetchall()
    return [str(r[0]) for r in rows]


def _assert_runtime_url_safe_for_shared(url) -> None:
    actual = (url.database or "").strip()
    _assert_safe_shared_test_target(actual)


def _assert_runtime_url_safe_for_disposable(url, *, expected_db_name: str) -> None:
    actual = (url.database or "").strip()
    assert_not_protected_db_name(actual, context="disposable test runtime URL")
    if actual != expected_db_name:
        raise DbSafetyError(
            "Disposable DB URL database name does not match validated target."
        )


def _acquire_test_db_lock(engine: Engine) -> psycopg.Connection:
    """Serialize pytest sessions against the same shared test DB. Fails safely if busy."""
    # Local import after env binding.
    from app.core.config import get_settings

    settings = get_settings()
    _assert_safe_shared_test_target(settings.db_name)
    lock_conn = psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password.get_secret_value(),
        dbname=SHARED_TEST_DB_NAME,
        autocommit=True,
    )
    with lock_conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        row = cur.fetchone()
        _assert_safe_shared_test_target(row[0] if row else "")
        cur.execute("SELECT pg_try_advisory_lock(%s)", (PYTEST_DB_LOCK_KEY,))
        locked = cur.fetchone()[0]
    if not locked:
        lock_conn.close()
        raise DbSafetyError(
            "Safety abort: another pytest session is already using myosotis_usa_squad_test. "
            "Refusing concurrent test execution."
        )
    return lock_conn


def _release_test_db_lock(lock_conn: psycopg.Connection | None) -> None:
    if lock_conn is None:
        return
    try:
        with lock_conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (PYTEST_DB_LOCK_KEY,))
        lock_conn.close()
    except Exception:
        try:
            lock_conn.close()
        except Exception:
            pass


def _bind_env_for_shared_mode() -> None:
    os.environ["DB_NAME"] = SHARED_TEST_DB_NAME
    os.environ["DATABASE_URL"] = ""


def _bind_env_for_disposable_mode() -> str:
    target = require_disposable_test_config(os.environ)
    # Bind runtime config explicitly to the validated disposable URL.
    # Never fall back to app DATABASE_URL / DB_NAME defaults.
    os.environ["DATABASE_URL"] = target.url.render_as_string(hide_password=False)
    os.environ["DB_NAME"] = target.database_name
    return target.database_name


@pytest.fixture(scope="session")
def test_db_mode() -> str:
    return resolve_test_mode(os.environ)


@pytest.fixture(scope="session")
def disposable_db_name(test_db_mode: str) -> str | None:
    if test_db_mode != "disposable":
        return None
    return require_disposable_test_config(os.environ).database_name


@pytest.fixture(scope="session")
def test_alembic_config(test_db_mode: str, disposable_db_name: str | None) -> Config:
    """Build Alembic config for the selected safe test mode."""
    from app.core.config import get_settings

    if test_db_mode == "disposable":
        # Revalidate and bind env in case fixture ordering changes.
        bound_name = _bind_env_for_disposable_mode()
        assert disposable_db_name == bound_name
    else:
        _bind_env_for_shared_mode()

    get_settings.cache_clear()
    settings = get_settings()

    if test_db_mode == "disposable":
        assert disposable_db_name is not None
        url = settings.build_database_url()
        _assert_runtime_url_safe_for_disposable(url, expected_db_name=disposable_db_name)
    else:
        _assert_safe_shared_test_target(settings.db_name)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return cfg


@pytest.fixture(scope="session")
def test_engine(test_alembic_config: Config, test_db_mode: str, disposable_db_name: str | None) -> Generator[Engine, None, None]:
    """Provide test DB engine.

    Shared mode: preserve legacy strict behavior for myosotis_usa_squad_test.
    Disposable mode: allow only explicitly validated disposable DB.
    """
    from app.core.config import get_settings

    settings = get_settings()
    url = settings.build_database_url()

    if test_db_mode == "disposable":
        assert disposable_db_name is not None
        _assert_runtime_url_safe_for_disposable(url, expected_db_name=disposable_db_name)
    else:
        _assert_safe_shared_test_target(settings.db_name)
        _assert_runtime_url_safe_for_shared(url)

    engine = create_engine(url, pool_pre_ping=True)

    # Verify actual DB identity before any schema operation.
    with engine.connect() as conn:
        current_db = verify_connected_database(
            conn,
            expected_db_name=disposable_db_name if test_db_mode == "disposable" else SHARED_TEST_DB_NAME,
            context="test_engine preflight",
        )
        if current_db in PROTECTED_DB_NAMES and test_db_mode == "disposable":
            raise DbSafetyError("Disposable mode connected to protected DB.")

    lock_conn: psycopg.Connection | None = None
    try:
        head = _expected_alembic_head(test_alembic_config)
        with engine.begin() as conn:
            current_db = verify_connected_database(
                conn,
                expected_db_name=disposable_db_name if test_db_mode == "disposable" else SHARED_TEST_DB_NAME,
                context="test_engine migration precheck",
            )
            if test_db_mode == "shared":
                _assert_safe_shared_test_target(current_db)
                lock_conn = _acquire_test_db_lock(engine)
                # Re-verify after lock acquisition.
                verify_connected_database(
                    conn,
                    expected_db_name=SHARED_TEST_DB_NAME,
                    context="shared test_engine post-lock verification",
                )

            current_rev = _current_alembic_revision(conn)
            tables = _public_tables(conn)

        if current_rev == head:
            pass
        elif current_rev is None:
            non_alembic = [t for t in tables if t != "alembic_version"]
            if non_alembic:
                raise DbSafetyError(
                    "Safety abort: no alembic revision found but app tables exist in test DB. "
                    "Manual inspection/restoration approval required."
                )
            # Final identity check immediately before migration command.
            with engine.connect() as conn:
                verify_connected_database(
                    conn,
                    expected_db_name=disposable_db_name if test_db_mode == "disposable" else SHARED_TEST_DB_NAME,
                    context="alembic upgrade preflight",
                )
            command.upgrade(test_alembic_config, "head")
        else:
            raise DbSafetyError(
                f"Safety abort: test DB alembic revision '{current_rev}' is not head '{head}'. "
                "Refusing automatic migration."
            )

        with engine.connect() as conn:
            verify_connected_database(
                conn,
                expected_db_name=disposable_db_name if test_db_mode == "disposable" else SHARED_TEST_DB_NAME,
                context="test_engine post-setup verification",
            )
            current_rev = _current_alembic_revision(conn)
            if current_rev != head:
                raise DbSafetyError(
                    f"Safety abort: test DB revision '{current_rev}' != expected head '{head}' after setup."
                )

        yield engine
    finally:
        # IMPORTANT: no downgrade-to-base teardown. Preserve schema.
        engine.dispose()
        _release_test_db_lock(lock_conn)


@pytest.fixture(autouse=True)
def _clean_test_db(request: pytest.FixtureRequest, test_db_mode: str, disposable_db_name: str | None) -> Generator[None, None, None]:
    """Per-test isolation. Destructive TRUNCATE only on verified target DB.

    - shared mode: only myosotis_usa_squad_test (legacy behavior)
    - disposable mode: only explicitly validated disposable DB

    Tests marked with `@pytest.mark.no_db` skip DB engine creation/cleanup entirely.
    """
    if request.node.get_closest_marker("no_db"):
        yield
        return

    # Only create/connect engine for tests that actually need DB cleanup.
    test_engine: Engine = request.getfixturevalue("test_engine")
    expected = disposable_db_name if test_db_mode == "disposable" else SHARED_TEST_DB_NAME
    assert expected is not None

    with test_engine.begin() as conn:
        current_db = verify_connected_database(
            conn,
            expected_db_name=expected,
            context="autouse cleanup preflight",
        )
        if test_db_mode == "shared":
            _assert_safe_shared_test_target(current_db)
        else:
            assert_not_protected_db_name(current_db, context="disposable cleanup")

        tables = conn.execute(
            text(
                """
            SELECT tablename FROM pg_tables
            WHERE schemaname = 'public' AND tablename <> 'alembic_version'
            ORDER BY tablename
            """
            )
        ).scalars().all()
        if tables:
            joined = ", ".join(f'public."{t}"' for t in tables)
            conn.execute(text(f"TRUNCATE TABLE {joined} RESTART IDENTITY CASCADE"))
    yield


@pytest.fixture()
def db_conn(test_engine: Engine, test_db_mode: str, disposable_db_name: str | None) -> Generator[psycopg.Connection, None, None]:
    """Provide psycopg connection after verifying actual current_database()."""
    from app.core.config import get_settings

    expected = disposable_db_name if test_db_mode == "disposable" else SHARED_TEST_DB_NAME
    assert expected is not None
    settings = get_settings()
    url = settings.build_database_url()

    if test_db_mode == "disposable":
        _assert_runtime_url_safe_for_disposable(url, expected_db_name=expected)
        # Use URL from validated runtime config (disposable mode).
        with psycopg.connect(url.render_as_string(hide_password=False)) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_database()")
                row = cur.fetchone()
                actual = row[0] if row else ""
            if actual != expected or actual in PROTECTED_DB_NAMES:
                raise DbSafetyError("Disposable db_conn connected to unexpected/protected database.")
            yield conn
            conn.rollback()
        return

    # Shared mode legacy path.
    _assert_safe_shared_test_target(settings.db_name)
    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password.get_secret_value(),
        dbname=SHARED_TEST_DB_NAME,
    ) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database()")
            row = cur.fetchone()
            _assert_safe_shared_test_target(row[0] if row else "")
        yield conn
        conn.rollback()
