"""Production-only Owner bootstrap CLI (P0-2).

Safety: fail-closed. NO DB access unless all explicit production guards pass.
- Requires APP_ENV=production
- Requires explicit confirmation token
- Requires explicit expected DB name/host (no defaults, no fallback)
- Verifies configured DATABASE_URL target and SELECT current_database()
- Rejects protected/staging/test/known-staging targets
- Refuses if any active Owner already exists
- No password/secret/connection string output
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.core.security import hash_password
from production_db_safety import (
    DEFAULT_REQUIRED_ALEMBIC_REVISION,
    KNOWN_STAGING_DB_NAMES,
    KNOWN_STAGING_HOSTS,
    PROTECTED_DB_NAMES,
    PRODUCTION_BOOTSTRAP_CONFIRM_TOKEN,
    fail,
    mask_identifier,
    require_database_url_configured,
    validate_app_env,
    validate_confirmation,
    validate_expected_identity,
    validate_runtime_target,
    MAX_DISPLAY_NAME_LENGTH,
    MAX_PASSWORD_LENGTH,
    MAX_USERNAME_LENGTH,
    MIN_PASSWORD_LENGTH,
    USERNAME_RE,
)


def _validate_username(username: str) -> str:
    normalized = (username or "").strip()
    if not normalized:
        fail("--username is required.")
    if len(normalized) > MAX_USERNAME_LENGTH:
        fail("Username is too long.")
    if not USERNAME_RE.fullmatch(normalized):
        fail("Username may only contain letters, numbers, dot, underscore, or dash.")
    return normalized


def _validate_display_name(display_name: str) -> str:
    name = (display_name or "").strip()
    if not name:
        fail("--display-name is required.")
    if len(name) > MAX_DISPLAY_NAME_LENGTH:
        fail("Display name is too long.")
    return name


def _validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        fail(f"Password must be at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > MAX_PASSWORD_LENGTH:
        fail("Password is too long.")
    return password


def _read_password(args: argparse.Namespace) -> str:
    if args.password_env:
        name = args.password_env.strip()
        value = os.environ.get(name)
        if value is None:
            fail(f"Password env var '{name}' is not set.")
        return value
    pw1 = getpass.getpass("Production Owner password (hidden): ")
    pw2 = getpass.getpass("Confirm production Owner password: ")
    if pw1 != pw2:
        fail("Passwords do not match.")
    return pw1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Create the FIRST active Owner in PRODUCTION DB only (manual, fail-closed)."
    )
    p.add_argument("--username", required=True, help="Owner username (explicit; no default)")
    p.add_argument("--display-name", required=True, help="Owner display name (explicit; no default)")
    p.add_argument("--expected-db-name", required=True, help="Explicit expected production DB name")
    p.add_argument("--expected-host", required=True, help="Explicit expected production DB host")
    p.add_argument(
        "--confirm-production",
        required=True,
        help=f"Required confirmation token: {PRODUCTION_BOOTSTRAP_CONFIRM_TOKEN}",
    )
    p.add_argument(
        "--password-env",
        help="Name of env var containing password (preferred over interactive prompt). Value is never printed.",
    )
    p.add_argument(
        "--yes",
        action="store_true",
        help="Required final confirmation flag (non-interactive safety latch).",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    validate_confirmation(
        provided=bool(args.yes),
        token=args.confirm_production,
        expected_token=PRODUCTION_BOOTSTRAP_CONFIRM_TOKEN,
        flag_name="--confirm-production/--yes",
    )

    settings = Settings()
    validate_app_env(settings.app_env)
    require_database_url_configured(settings.database_url.get_secret_value())

    expected = validate_expected_identity(
        expected_db_name=args.expected_db_name,
        expected_host=args.expected_host,
    )

    url = settings.build_database_url()
    validate_runtime_target(
        configured_db_name=url.database or "",
        configured_host=url.host or "",
        configured_port=url.port,
        expected=expected,
    )

    username = _validate_username(args.username)
    display_name = _validate_display_name(args.display_name)
    password = _validate_password(_read_password(args))

    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.begin() as conn:
            current_db = conn.execute(text("SELECT current_database()")).scalar_one()
            if current_db != expected.db_name:
                fail("Connected database does not match expected production DB name.")
            if current_db in PROTECTED_DB_NAMES or current_db in KNOWN_STAGING_DB_NAMES:
                fail("Connected database is protected/staging. Refusing.")

            # Best-effort host identity check via runtime config only (no secret print).
            # SQL-level host checks vary by provider; fail closed when we cannot trust target.
            runtime_host = (url.host or "").strip()
            if runtime_host != expected.host or runtime_host in KNOWN_STAGING_HOSTS:
                fail("Database host identity check failed.")

            rev_rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            if len(rev_rows) != 1 or rev_rows[0][0] != DEFAULT_REQUIRED_ALEMBIC_REVISION:
                fail(
                    "Alembic revision check failed. Expected exactly one revision "
                    f"'{DEFAULT_REQUIRED_ALEMBIC_REVISION}'."
                )

            conn.execute(text("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE"))

            active_owner = conn.execute(
                text("SELECT id FROM users WHERE role='owner' AND is_active=TRUE LIMIT 1")
            ).fetchone()
            if active_owner is not None:
                fail("An active Owner already exists. Refusing to create duplicate.", exit_code=3)

            existing = conn.execute(
                text("SELECT id FROM users WHERE username=:u"),
                {"u": username},
            ).fetchone()
            if existing is not None:
                fail("Username already exists.", exit_code=4)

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
                    "after_json": json.dumps(
                        {
                            "id": user_id,
                            "username": username,
                            "display_name": display_name,
                            "role": "owner",
                            "is_active": True,
                            "bootstrap": True,
                            "environment": "production",
                        }
                    ),
                    "correlation_id": str(uuid4()),
                },
            )

            post_owner_count = conn.execute(
                text("SELECT COUNT(*) FROM users WHERE role='owner' AND is_active=TRUE")
            ).scalar_one()
            if int(post_owner_count) != 1:
                fail("Post-bootstrap owner count verification failed.", exit_code=5)
    finally:
        engine.dispose()

    print("OK: Production Owner bootstrap created.")
    print(f"username={username}")
    print("role=owner")
    print(f"database={mask_identifier(expected.db_name)}")
    print(f"host={mask_identifier(expected.host)}")
    print("environment=production")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

