"""Staging-only Owner bootstrap CLI (Phase D3-A).

Safety: explicit staging target verification required. Fail-closed.
- Requires APP_ENV=staging
- Requires explicit expected DB name/host confirmation
- Verifies SELECT current_database() matches expected staging DB
- Rejects protected DBs and any non-allowed target
- No auto-run on startup, no password output
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import re
import sys
from pathlib import Path
from uuid import uuid4

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.core.security import hash_password

PROTECTED_DB_NAMES = {"myosotis_usa_squad", "myosotis_usa_squad_test"}
# Owner-approved staging target (Neon): project old-sound-21742685, branch br-gentle-moon-bi078rgo.
ALLOWED_STAGING_DB_NAME = "neondb"
ALLOWED_STAGING_HOST = "ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech"
# Explicit cross-environment deny: production host must never be accepted by staging scripts.
KNOWN_PRODUCTION_HOST = "ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech"
ALLOWED_DB_PORT = 5432
REQUIRED_ALEMBIC_REVISION = "0005_f2_user_mgmt_schema"
MIN_PASSWORD_LENGTH = 8
USERNAME_RE = re.compile(r"[A-Za-z0-9._-]+")
HOSTNAME_RE = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?" )


def _fail(message: str, exit_code: int = 2) -> "None":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(exit_code)


def _validate_hostname_canonical(host: str, *, field: str) -> str:
    h = (host or "").strip()
    if not h:
        _fail(f"{field} is required.")
    if h.endswith('.'):
        _fail(f"{field} must not use a trailing dot.")
    if h != h.lower():
        _fail(f"{field} must use lowercase canonical form.")
    if not HOSTNAME_RE.fullmatch(h) or '..' in h:
        _fail(f"{field} is malformed.")
    return h


def _validate_port(port: int | None, *, field: str) -> int:
    # Accept omitted port only when explicitly normalized to approved default (5432).
    effective = ALLOWED_DB_PORT if port is None else port
    if effective != ALLOWED_DB_PORT:
        _fail(f"{field} must use port {ALLOWED_DB_PORT}.")
    return effective


def _validate_settings(settings: Settings, *, expected_db_name: str, expected_host: str) -> None:
    if (settings.app_env or "").strip().lower() != "staging":
        _fail("APP_ENV must be 'staging' for this script.")
    if not settings.database_url.get_secret_value().strip():
        _fail("DATABASE_URL must be set explicitly for staging bootstrap (no DB_* fallback).")
    if expected_db_name != ALLOWED_STAGING_DB_NAME:
        _fail(f"Expected DB name must be '{ALLOWED_STAGING_DB_NAME}'.")
    expected_host_clean = _validate_hostname_canonical(expected_host, field="--expected-host")
    if expected_host_clean == KNOWN_PRODUCTION_HOST:
        _fail("Expected host matches the approved production host. Refusing staging target.")
    if expected_host_clean != ALLOWED_STAGING_HOST:
        _fail("Expected host is not the approved staging host. Refusing.")
    # quick denylist by configured URL before connect
    url = settings.build_database_url()
    db_name = (url.database or "").strip()
    host = _validate_hostname_canonical(url.host or "", field="Configured DATABASE_URL host")
    port = _validate_port(url.port, field="Configured DATABASE_URL port")
    if db_name in PROTECTED_DB_NAMES:
        _fail(f"Refusing protected database target '{db_name}'.")
    if db_name != expected_db_name:
        _fail("Configured DATABASE_URL database name does not match --expected-db-name.")
    if host != expected_host_clean:
        _fail("Configured DATABASE_URL host does not match --expected-host.")
    if host == KNOWN_PRODUCTION_HOST:
        _fail("Configured DATABASE_URL host matches the approved production host. Refusing.")
    if host != ALLOWED_STAGING_HOST:
        _fail("Configured DATABASE_URL host is not the approved staging host. Refusing.")
    if port != ALLOWED_DB_PORT:
        _fail("Configured DATABASE_URL port is not the approved staging port. Refusing.")


def _validate_username(username: str) -> str:
    normalized = username.strip()
    if not normalized:
        _fail("Username is required.")
    if len(normalized) > 64:
        _fail("Username is too long.")
    if not USERNAME_RE.fullmatch(normalized):
        _fail("Username may only contain letters, numbers, dot, underscore, or dash.")
    return normalized


def _validate_display_name(display_name: str) -> str:
    name = display_name.strip()
    if not name:
        _fail("Display name is required.")
    if len(name) > 120:
        _fail("Display name is too long.")
    return name


def _validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        _fail(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > 256:
        _fail("Password is too long.")
    return password


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Create the first active Owner in STAGING DB only (manual, fail-closed).")
    p.add_argument("--username", default="OWNER_USA", help="Owner username (default: OWNER_USA)")
    p.add_argument("--display-name", default="OWNER_USA", help="Owner display name (default: OWNER_USA)")
    p.add_argument("--expected-db-name", required=True, help="Explicit expected staging DB name (must be neondb)")
    p.add_argument("--expected-host", required=True, help="Explicit expected staging DB host")
    p.add_argument("--password-env", help="Name of env var containing password (preferred).")
    p.add_argument("--yes", action="store_true", help="Confirm intentional staging bootstrap.")
    return p


def _read_password(args: argparse.Namespace) -> str:
    if args.password_env:
        name = args.password_env.strip()
        val = os.environ.get(name)
        if val is None:
            _fail(f"Password env var '{name}' is not set.")
        return val
    pw1 = getpass.getpass("Staging Owner password (min 8 chars, hidden): ")
    pw2 = getpass.getpass("Confirm staging Owner password: ")
    if pw1 != pw2:
        _fail("Passwords do not match.")
    return pw1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.yes:
        _fail("Missing --yes confirmation.")

    settings = Settings()
    expected_db_name = args.expected_db_name.strip()
    expected_host = args.expected_host.strip()
    _validate_settings(settings, expected_db_name=expected_db_name, expected_host=expected_host)

    username = _validate_username(args.username)
    display_name = _validate_display_name(args.display_name)
    password = _validate_password(_read_password(args))

    url = settings.build_database_url()
    if (url.database or "").strip() != expected_db_name or (url.host or "").strip() != expected_host:
        _fail("Effective DB URL target mismatch before connect.")

    engine = create_engine(url, pool_pre_ping=True)
    with engine.begin() as conn:
        current = conn.execute(text("SELECT current_database()")).scalar_one()
        if current != expected_db_name:
            _fail(f"Connected database is '{current}', expected '{expected_db_name}'.")
        if current in PROTECTED_DB_NAMES or current != ALLOWED_STAGING_DB_NAME:
            _fail("Connected database is not the allowed staging database.")
        runtime_host = _validate_hostname_canonical(url.host or "", field="Configured DATABASE_URL host")
        runtime_port = _validate_port(url.port, field="Configured DATABASE_URL port")
        if (
            runtime_host == KNOWN_PRODUCTION_HOST
            or runtime_host != ALLOWED_STAGING_HOST
            or runtime_port != ALLOWED_DB_PORT
        ):
            _fail("Runtime database host identity check failed for staging target.")

        rev_rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        if len(rev_rows) != 1 or rev_rows[0][0] != REQUIRED_ALEMBIC_REVISION:
            rev = rev_rows[0][0] if len(rev_rows) == 1 else None
            _fail(f"Alembic revision '{rev}' does not match required '{REQUIRED_ALEMBIC_REVISION}'.")

        conn.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

        active_owner = conn.execute(
            text("SELECT id FROM users WHERE role='owner' AND is_active=TRUE LIMIT 1")
        ).fetchone()
        if active_owner is not None:
            _fail("An active Owner already exists. Refusing to create duplicate.", exit_code=3)

        existing = conn.execute(text("SELECT id FROM users WHERE username=:u"), {"u": username}).fetchone()
        if existing is not None:
            _fail("Username already exists.", exit_code=4)

        user_id = str(uuid4())
        conn.execute(
            text(
                """
                INSERT INTO users (id, username, password_hash, display_name, role, is_active)
                VALUES (:id, :username, :password_hash, :display_name, 'owner', TRUE)
                """
            ),
            {
                "id": user_id,
                "username": username,
                "password_hash": hash_password(password),
                "display_name": display_name,
            },
        )

        conn.execute(
            text(
                """
                INSERT INTO audit_logs (
                    id, actor_type, actor_user_id, actor_agent_id, action, entity_type, entity_id,
                    before_json, after_json, source_channel, correlation_id
                ) VALUES (
                    :id, 'system', NULL, NULL, :action, 'user', :entity_id,
                    NULL, CAST(:after_json AS jsonb), 'system', :correlation_id
                )
                """
            ),
            {
                "id": str(uuid4()),
                "action": "user.bootstrap_owner_created",
                "entity_id": user_id,
                "after_json": json.dumps({
                    "id": user_id,
                    "username": username,
                    "display_name": display_name,
                    "role": "owner",
                    "is_active": True,
                    "bootstrap": True,
                    "environment": "staging",
                }),
                "correlation_id": str(uuid4()),
            },
        )

        post_owner_count = conn.execute(
            text("SELECT COUNT(*) FROM users WHERE role='owner' AND is_active=TRUE")
        ).scalar_one()
        if int(post_owner_count) != 1:
            _fail("Post-bootstrap owner count verification failed.")

    engine.dispose()
    print("OK: Staging Owner bootstrap created.")
    print(f"username={username}")
    print("role=owner")
    print(f"database={expected_db_name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
