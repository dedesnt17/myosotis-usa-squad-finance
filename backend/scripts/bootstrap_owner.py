"""Local-only Owner bootstrap CLI (Phase C2-A).

Safety: targets ONLY myosotis_usa_squad_test. No API endpoint, no auth bypass for app.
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

# Ensure backend/ is importable when run as script.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.core.security import hash_password

ALLOWED_DB_NAME = "myosotis_usa_squad_test"
REQUIRED_ALEMBIC_REVISION = "0005_f2_user_mgmt_schema"
MIN_PASSWORD_LENGTH = 8
USERNAME_RE = re.compile(r"[A-Za-z0-9._-]+")


def _fail(message: str, exit_code: int = 2) -> "None":
    print(f"ERROR: {message}", file=sys.stderr)
    raise SystemExit(exit_code)


def _validate_config(settings: Settings) -> None:
    db_name = (settings.db_name or "").strip()
    database_url = settings.database_url.get_secret_value().strip()
    if database_url:
        _fail("DATABASE_URL is set/overridden; refusing ambiguous configuration. Unset DATABASE_URL for this CLI.")
    if db_name != ALLOWED_DB_NAME:
        _fail(f"Refusing to run against DB_NAME='{db_name}'. Allowed only: '{ALLOWED_DB_NAME}'.")
    if not settings.has_database_password() and not database_url:
        _fail("Database password is not configured.")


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
    p = argparse.ArgumentParser(description="Create the first active Owner in myosotis_usa_squad_test (local-only).")
    p.add_argument("--username", help="Owner username (will be prompted if omitted)")
    p.add_argument("--display-name", help="Owner display name (will be prompted if omitted)")
    p.add_argument("--password-env", help="Name of env var containing password (preferred for non-interactive local use).")
    p.add_argument("--yes", action="store_true", help="Confirm you understand this targets the test DB only.")
    return p


def _read_password(args: argparse.Namespace) -> str:
    if args.password_env:
        name = args.password_env.strip()
        val = os.environ.get(name)
        if val is None:
            _fail(f"Password env var '{name}' is not set.")
        return val
    pw1 = getpass.getpass("Owner password (min 8 chars, hidden): ")
    pw2 = getpass.getpass("Confirm owner password: ")
    if pw1 != pw2:
        _fail("Passwords do not match.")
    return pw1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if not args.yes:
        _fail("Missing --yes confirmation. This CLI may only be used intentionally for myosotis_usa_squad_test.")

    settings = Settings()
    _validate_config(settings)

    username = _validate_username(args.username or input("Owner username: "))
    display_name = _validate_display_name(args.display_name or input("Owner display name: "))
    password = _validate_password(_read_password(args))

    url = settings.build_database_url()
    if (url.database or "") != ALLOWED_DB_NAME:
        _fail("Effective DB URL target is not the approved test database.")

    engine = create_engine(url, pool_pre_ping=True)
    with engine.begin() as conn:
        current = conn.execute(text("SELECT current_database()")).scalar_one()
        if current != ALLOWED_DB_NAME:
            _fail(f"Connected database is '{current}', expected '{ALLOWED_DB_NAME}'.")

        rev_rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        if len(rev_rows) != 1 or rev_rows[0][0] != REQUIRED_ALEMBIC_REVISION:
            rev = rev_rows[0][0] if len(rev_rows) == 1 else None
            _fail(f"Alembic revision '{rev}' does not match required '{REQUIRED_ALEMBIC_REVISION}'.")

        # Lock to reduce race window; DB partial unique index is the final guard.
        conn.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

        active_owner = conn.execute(
            text("SELECT id FROM users WHERE role='owner' AND is_active=TRUE LIMIT 1")
        ).fetchone()
        if active_owner is not None:
            _fail("An active Owner already exists. Refusing to create or modify accounts.", exit_code=3)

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

        # Audit row (no secrets). System actor; follows existing audit schema.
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
                }),
                "correlation_id": str(uuid4()),
            },
        )

    engine.dispose()

    # Never print password/hash/token.
    print("OK: Owner bootstrap created in myosotis_usa_squad_test.")
    print(f"username={username}")
    print("role=owner")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
