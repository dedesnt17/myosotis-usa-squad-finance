"""Safety helpers for pytest DB isolation.

Pure validation helpers are intentionally separated from conftest fixtures so they
can be unit-tested without importing DB engines or touching real databases.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Mapping

from sqlalchemy.engine import URL, make_url

PROTECTED_DB_NAMES = frozenset({"myosotis_usa_squad", "myosotis_usa_squad_test"})
SHARED_TEST_DB_NAME = "myosotis_usa_squad_test"
DISPOSABLE_MODE = "disposable"
SHARED_MODE = "shared"
ALLOWED_TEST_MODES = frozenset({SHARED_MODE, DISPOSABLE_MODE})

# Explicit local-only hosts for disposable mode. Fail closed for anything else.
ALLOWED_DISPOSABLE_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})

# Extra allowlist marker: disposable DB name must clearly indicate disposable intent.
REQUIRED_DISPOSABLE_NAME_TOKEN = "disposable"


class DbSafetyError(RuntimeError):
    """Raised when test DB safety checks fail."""


@dataclass(frozen=True)
class DisposableDbTarget:
    url: URL
    database_name: str
    host: str | None
    port: int | None
    username: str | None
    drivername: str

    def safe_summary(self) -> dict[str, Any]:
        # Never include password or full URL.
        return {
            "drivername": self.drivername,
            "host": self.host,
            "port": self.port,
            "database": self.database_name,
            "username": self.username,
        }


def _getenv(name: str, environ: Mapping[str, str] | None = None) -> str:
    source = os.environ if environ is None else environ
    return str(source.get(name, "") or "").strip()


def resolve_test_mode(environ: Mapping[str, str] | None = None) -> str:
    mode = _getenv("MYOSOTIS_TEST_MODE", environ) or SHARED_MODE
    if mode not in ALLOWED_TEST_MODES:
        raise DbSafetyError(
            f"Invalid MYOSOTIS_TEST_MODE='{mode}'. Allowed: shared|disposable."
        )
    # Fail closed on ambiguous partial disposable config.
    disposable_url = _getenv("MYOSOTIS_DISPOSABLE_DATABASE_URL", environ)
    allow_flag = _getenv("MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS", environ)
    if mode == SHARED_MODE and (disposable_url or allow_flag == "1"):
        raise DbSafetyError(
            "Ambiguous test DB config: disposable env vars are set but MYOSOTIS_TEST_MODE is not 'disposable'."
        )
    return mode


def assert_not_protected_db_name(db_name: str | None, *, context: str) -> str:
    name = (db_name or "").strip()
    if not name:
        raise DbSafetyError(f"Missing database name for {context}.")
    if name in PROTECTED_DB_NAMES:
        raise DbSafetyError(
            f"Protected database '{name}' is not allowed for {context}."
        )
    return name


def validate_disposable_database_url(url_str: str | None) -> DisposableDbTarget:
    raw = (url_str or "").strip()
    if not raw:
        raise DbSafetyError("MYOSOTIS_DISPOSABLE_DATABASE_URL is required in disposable test mode.")

    try:
        url = make_url(raw)
    except Exception as exc:
        raise DbSafetyError("Invalid MYOSOTIS_DISPOSABLE_DATABASE_URL.") from exc

    db_name = assert_not_protected_db_name(url.database, context="disposable test database")
    if REQUIRED_DISPOSABLE_NAME_TOKEN not in db_name:
        raise DbSafetyError(
            "Disposable database name must contain 'disposable' to prevent ambiguous targets."
        )

    host = (url.host or "").strip().lower() or None
    if host not in ALLOWED_DISPOSABLE_HOSTS:
        raise DbSafetyError(
            "Disposable test DB host must be an explicit local host (localhost/127.0.0.1/::1)."
        )

    if not url.username:
        raise DbSafetyError("Disposable test DB URL must include an explicit username.")

    driver = (url.drivername or "").strip()
    if driver not in {"postgresql+psycopg", "postgresql+psycopg2", "postgresql"}:
        # Allow common postgres driver names, but reject unknown/ambiguous drivers.
        if not driver.startswith("postgresql"):
            raise DbSafetyError("Disposable test DB URL must use a PostgreSQL driver.")

    return DisposableDbTarget(
        url=url,
        database_name=db_name,
        host=host,
        port=url.port,
        username=url.username,
        drivername=driver,
    )


def require_disposable_test_config(environ: Mapping[str, str] | None = None) -> DisposableDbTarget:
    mode = resolve_test_mode(environ)
    if mode != DISPOSABLE_MODE:
        raise DbSafetyError("Disposable test config requested but MYOSOTIS_TEST_MODE is not 'disposable'.")

    allow_flag = _getenv("MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS", environ)
    if allow_flag != "1":
        raise DbSafetyError(
            "MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS=1 is required for disposable DB tests."
        )

    target = validate_disposable_database_url(_getenv("MYOSOTIS_DISPOSABLE_DATABASE_URL", environ))

    # Never allow falling back to normal app DATABASE_URL. It must not be used as disposable source.
    # (Presence of DATABASE_URL is allowed only if explicitly equal? No: ignore but never use.)
    return target


def verify_connected_database(connection: Any, *, expected_db_name: str, context: str) -> str:
    """Verify actual DB identity before any destructive/migration action."""
    expected = assert_not_protected_db_name(expected_db_name, context=context)
    row = connection.execute(_sql("SELECT current_database()")).scalar_one()
    actual = str(row or "").strip()
    if not actual:
        raise DbSafetyError(f"Unable to verify current_database() for {context}.")
    if actual in PROTECTED_DB_NAMES:
        raise DbSafetyError(
            f"Connected to protected database '{actual}' during {context}; refusing operation."
        )
    if actual != expected:
        raise DbSafetyError(
            f"Connected database mismatch for {context}: expected '{expected}', got '{actual}'."
        )
    return actual


def _sql(text: str):
    # Local import to keep module import light for pure validation tests.
    from sqlalchemy import text as sql_text

    return sql_text(text)
