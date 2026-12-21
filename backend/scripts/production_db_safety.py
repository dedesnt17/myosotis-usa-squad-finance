"""Shared fail-closed safety guards for production bootstrap/seed scripts.

This module contains NO secrets and performs NO database connections.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass

PROTECTED_DB_NAMES = {
    "myosotis_usa_squad",
    "myosotis_usa_squad_test",
    "myosotis_usa_squad_staging",
}

# Owner-approved Neon environment identities (P0-4A).
# Hostname is the environment identity anchor. DB name may be shared (neondb),
# so DB name is never the sole allow/deny decision.
APPROVED_PRODUCTION_DB_NAME = "neondb"
APPROVED_PRODUCTION_HOST = "ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech"
APPROVED_STAGING_DB_NAME = "neondb"
APPROVED_STAGING_HOST = "ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech"
APPROVED_DB_PORT = 5432

KNOWN_STAGING_DB_NAMES = {
    "myosotis_usa_squad_staging",
}
KNOWN_STAGING_HOSTS = {
    APPROVED_STAGING_HOST,
}

REQUIRED_APP_ENV = "production"
DEFAULT_REQUIRED_ALEMBIC_REVISION = "0005_f2_user_mgmt_schema"

USERNAME_RE = re.compile(r"[A-Za-z0-9._-]+")
HOSTNAME_RE = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 256
MAX_USERNAME_LENGTH = 64
MAX_DISPLAY_NAME_LENGTH = 120

PRODUCTION_BOOTSTRAP_CONFIRM_TOKEN = "BOOTSTRAP_PRODUCTION_OWNER"
PRODUCTION_SEED_CONFIRM_TOKEN = "SEED_PRODUCTION_AGENTS"


def fail(message: str, exit_code: int = 2) -> "None":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(exit_code)


def mask_identifier(value: str) -> str:
    """Return a non-secret, non-reversible label for logs/errors."""
    if not value:
        return "(empty)"
    if len(value) <= 6:
        return value[0] + "***"
    return f"{value[:3]}***{value[-2:]}"


@dataclass(frozen=True)
class DbIdentity:
    db_name: str
    host: str
    port: int


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _validate_hostname_canonical(host: str, *, field: str) -> str:
    h = _clean(host)
    if not h:
        fail(f"{field} is required.")
    if h.endswith('.'):
        fail(f"{field} must not use a trailing dot.")
    if h != h.lower():
        fail(f"{field} must use lowercase canonical form.")
    if not HOSTNAME_RE.fullmatch(h) or '..' in h:
        fail(f"{field} is malformed.")
    return h


def _validate_port(port: int | None, *, field: str) -> int:
    # Accept omitted port only when explicitly normalized to approved default (5432).
    effective = APPROVED_DB_PORT if port is None else port
    if effective != APPROVED_DB_PORT:
        fail(f"{field} must use port {APPROVED_DB_PORT}.")
    return effective


def validate_expected_identity(*, expected_db_name: str, expected_host: str) -> DbIdentity:
    db_name = _clean(expected_db_name)
    host = _validate_hostname_canonical(expected_host, field="--expected-host")
    if not db_name:
        fail("--expected-db-name is required.")
    if db_name in PROTECTED_DB_NAMES:
        fail("Expected DB name is a protected database. Refusing.")
    if host == APPROVED_STAGING_HOST:
        fail("Expected host matches the approved staging host. Refusing.")
    if host != APPROVED_PRODUCTION_HOST:
        fail("Expected host is not the approved production host. Refusing.")
    if db_name != APPROVED_PRODUCTION_DB_NAME:
        fail("Expected DB name does not match the approved production database. Refusing.")
    return DbIdentity(db_name=db_name, host=host, port=APPROVED_DB_PORT)


def validate_runtime_target(
    *,
    configured_db_name: str,
    configured_host: str,
    configured_port: int | None,
    expected: DbIdentity,
) -> None:
    cfg_db = _clean(configured_db_name)
    cfg_host = _validate_hostname_canonical(configured_host, field="Configured DATABASE_URL host")
    cfg_port = _validate_port(configured_port, field="Configured DATABASE_URL port")
    if not cfg_db:
        fail("Configured DATABASE_URL database name is missing.")
    if cfg_db in PROTECTED_DB_NAMES:
        fail("Configured DATABASE_URL points to a protected database. Refusing.")
    if cfg_host == APPROVED_STAGING_HOST:
        fail("Configured DATABASE_URL points to the approved staging host. Refusing.")
    if cfg_host != APPROVED_PRODUCTION_HOST:
        fail("Configured DATABASE_URL host is not the approved production host. Refusing.")
    if cfg_db != APPROVED_PRODUCTION_DB_NAME:
        fail("Configured DATABASE_URL database name does not match the approved production database. Refusing.")
    if cfg_db != expected.db_name:
        fail("Configured DATABASE_URL database name does not match --expected-db-name.")
    if cfg_host != expected.host:
        fail("Configured DATABASE_URL host does not match --expected-host.")
    if cfg_port != expected.port:
        fail("Configured DATABASE_URL port does not match the approved production port.")


def validate_app_env(app_env: str | None) -> str:
    env = _clean(app_env).lower()
    if env != REQUIRED_APP_ENV:
        fail(f"APP_ENV must be '{REQUIRED_APP_ENV}' for this script.")
    return env


def require_database_url_configured(database_url: str | None) -> None:
    if not _clean(database_url):
        fail("DATABASE_URL must be set explicitly for production script (no DB_* fallback).")


def validate_confirmation(*, provided: bool, token: str | None, expected_token: str, flag_name: str) -> None:
    if not provided:
        fail(f"Missing {flag_name} confirmation.")
    if _clean(token) != expected_token:
        fail(f"Invalid confirmation token for {flag_name}.")
