"""Staging-only additive/idempotent seed for default AI agents (Phase D3-B).

Safety:
- Requires APP_ENV=staging
- Requires explicit expected DB name/host confirmation
- Verifies SELECT current_database() before changes
- Rejects protected DBs and any non-allowed target
- Additive only (no delete/truncate/reset), safe to rerun
- No OpenRouter/provider calls
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from uuid import uuid4

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from sqlalchemy import create_engine, text

from app.core.config import Settings

PROTECTED_DB_NAMES = {"myosotis_usa_squad", "myosotis_usa_squad_test"}
# Owner-approved staging target (Neon): project old-sound-21742685, branch br-gentle-moon-bi078rgo.
ALLOWED_STAGING_DB_NAME = "neondb"
ALLOWED_STAGING_HOST = "ep-curly-field-bit2dihq.c-5.ap-southeast-1.aws.neon.tech"
# Explicit cross-environment deny: production host must never be accepted by staging scripts.
KNOWN_PRODUCTION_HOST = "ep-dawn-mountain-bi8yj7qt.c-5.ap-southeast-1.aws.neon.tech"
ALLOWED_DB_PORT = 5432
REQUIRED_ALEMBIC_REVISION = "0005_f2_user_mgmt_schema"
HOSTNAME_RE = re.compile(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?" )

# Definitions derived from source of truth:
# - app.models.identity.Agent constraints
# - app.core.agent_permissions AGENT_* scopes
# - app.services.ai_runtime_service AGENT_SYSTEM_INSTRUCTIONS
AGENT_SEEDS = [
    {
        "key": "ran",
        "display_name": "Ran",
        "role_description": "Content operations agent. Drafts content only; no finance access/mutation and no approvals/posts/settings changes.",
        "access_scope": "content_draft_only",
    },
    {
        "key": "char",
        "display_name": "Char",
        "role_description": "Finance drafting agent (AI Accountant). May prepare finance drafts only; cannot approve/post/reverse or change balances/COA/config.",
        "access_scope": "finance_draft_only",
    },
    {
        "key": "racha",
        "display_name": "Racha",
        "role_description": "Finance read-only analysis agent. May summarize/analyze finance info only; no finance mutations or config changes.",
        "access_scope": "finance_readonly",
    },
]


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
        _fail("DATABASE_URL must be set explicitly for staging seed (no DB_* fallback).")
    if expected_db_name != ALLOWED_STAGING_DB_NAME:
        _fail(f"Expected DB name must be '{ALLOWED_STAGING_DB_NAME}'.")
    expected_host_clean = _validate_hostname_canonical(expected_host, field="--expected-host")
    if expected_host_clean == KNOWN_PRODUCTION_HOST:
        _fail("Expected host matches the approved production host. Refusing staging target.")
    if expected_host_clean != ALLOWED_STAGING_HOST:
        _fail("Expected host is not the approved staging host. Refusing.")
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


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Seed default AI agents (ran/char/racha) in STAGING DB only. Additive/idempotent.")
    p.add_argument("--expected-db-name", required=True, help="Explicit expected staging DB name (must be neondb)")
    p.add_argument("--expected-host", required=True, help="Explicit expected staging DB host")
    p.add_argument("--yes", action="store_true", help="Confirm intentional staging seed.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.yes:
        _fail("Missing --yes confirmation.")

    settings = Settings()
    expected_db_name = args.expected_db_name.strip()
    expected_host = args.expected_host.strip()
    _validate_settings(settings, expected_db_name=expected_db_name, expected_host=expected_host)

    url = settings.build_database_url()
    engine = create_engine(url, pool_pre_ping=True)
    inserted = []
    skipped = []
    with engine.begin() as conn:
        current = conn.execute(text("SELECT current_database()")).scalar_one()
        if current != expected_db_name or current in PROTECTED_DB_NAMES or current != ALLOWED_STAGING_DB_NAME:
            _fail(f"Connected database '{current}' is not the allowed staging database.")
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

        # Additive only: insert missing keys; do not overwrite existing rows.
        for seed in AGENT_SEEDS:
            existing = conn.execute(text("SELECT id, is_active FROM agents WHERE key=:k"), {"k": seed["key"]}).fetchone()
            if existing is not None:
                skipped.append({"key": seed["key"], "reason": "already_exists", "is_active": bool(existing[1])})
                continue
            agent_id = str(uuid4())
            conn.execute(
                text(
                    """
                    INSERT INTO agents (id, key, display_name, role_description, access_scope, is_active)
                    VALUES (:id, :key, :display_name, :role_description, :access_scope, TRUE)
                    """
                ),
                {"id": agent_id, **seed},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO audit_logs (
                        id, actor_type, actor_user_id, actor_agent_id, action, entity_type, entity_id,
                        before_json, after_json, source_channel, correlation_id
                    ) VALUES (
                        :id, 'system', NULL, NULL, :action, 'agent', :entity_id,
                        NULL, CAST(:after_json AS jsonb), 'system', :correlation_id
                    )
                    """
                ),
                {
                    "id": str(uuid4()),
                    "action": "agent.seed_created",
                    "entity_id": agent_id,
                    "after_json": json.dumps({**seed, "id": agent_id, "is_active": True, "environment": "staging"}),
                    "correlation_id": str(uuid4()),
                },
            )
            inserted.append(seed["key"])

        rows = conn.execute(text("SELECT key, is_active FROM agents WHERE key IN ('ran','char','racha') ORDER BY key")).fetchall()
        present = {r[0]: bool(r[1]) for r in rows}
        missing = [k for k in ["char", "racha", "ran"] if k not in present]  # char prioritized in reporting
        if missing:
            _fail(f"Post-seed verification failed; missing agents: {missing}")

    engine.dispose()
    print("OK: Staging agent seed completed (additive/idempotent).")
    print(f"database={expected_db_name}")
    print(f"inserted={','.join(inserted) if inserted else '(none)'}")
    print(f"skipped={','.join([s['key'] for s in skipped]) if skipped else '(none)'}")
    print("verified=ran,char,racha")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
