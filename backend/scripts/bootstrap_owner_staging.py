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
REQUIRED_ALEMBIC_REVISION = "0005_f2_user_mgmt_schema"
MIN_PASSWORD_LENGTH = 8
USERNAME_RE = re.compile(r"[A-Za-z0-9._-]+")


def _fail(message: str, exit_code: int = 2) -> "None":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(exit_code)


def _validate_settings(settings: Settings, *, expected_db_name: str, expected_host: str) -> None:
    if (settings.app_env or "").strip().lower() != "staging":
        _fail("APP_ENV must be 'staging' for this script.")
    if not settings.database_url.get_secret_value().strip():
        _fail("DATABASE_URL must be set explicitly for staging bootstrap (no DB_* fallback).")
    if expected_db_name != ALLOWED_STAGING_DB_NAME:
        _fail(f"Expected DB name must be '{ALLOWED_STAGING_DB_NAME}'.")
    if not expected_host.strip():
        _fail("--expected-host is required.")
    # quick denylist by configured URL before connect
    url = settings.build_database_url()
    db_name = (url.database or "").strip()
    host = (url.host or "").strip()
    if db_name in PROTECTED_DB_NAMES:
        _fail(f"Refusing protected database target '{db_name}'.")
    if db_name != expected_db_name:
        _fail("Configured DATABASE_URL database name does not match --expected-db-name.")
    if host != expected_host.strip():
        _fail("Configured DATABASE_URL host does not match --expected-host.")
    if not host:
        _fail("DATABASE_URL host missing.")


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
