"""Production-only additive/idempotent seed for default AI agents (P0-2).

Safety: fail-closed. NO DB access unless all explicit production guards pass.
- Requires APP_ENV=production
- Requires explicit confirmation token
- Requires explicit expected DB name/host (no defaults, no fallback)
- Verifies configured DATABASE_URL target and SELECT current_database()
- Rejects protected/staging/test/known-staging targets
- Additive/idempotent: inserts missing agent rows only
- If existing agent config differs, STOP with conflict (no silent overwrite)
- No OpenRouter/provider calls
"""

from __future__ import annotations

import argparse
import json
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
from production_db_safety import (
    DEFAULT_REQUIRED_ALEMBIC_REVISION,
    KNOWN_STAGING_DB_NAMES,
    KNOWN_STAGING_HOSTS,
    PROTECTED_DB_NAMES,
    PRODUCTION_SEED_CONFIRM_TOKEN,
    fail,
    mask_identifier,
    require_database_url_configured,
    validate_app_env,
    validate_confirmation,
    validate_expected_identity,
    validate_runtime_target,
)

# Definitions derived from existing source of truth:
# - app.models.identity.Agent constraints
# - app.core.agent_permissions AGENT_* scopes
# - app.services.ai_runtime_service AGENT_SYSTEM_INSTRUCTIONS
# Must match staging seed definitions unless source changes intentionally.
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
EXPECTED_KEYS = {"ran", "char", "racha"}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Seed default AI agents (ran/char/racha) in PRODUCTION DB only. Additive/idempotent."
    )
    p.add_argument("--expected-db-name", required=True, help="Explicit expected production DB name")
    p.add_argument("--expected-host", required=True, help="Explicit expected production DB host")
    p.add_argument(
        "--confirm-production",
        required=True,
        help=f"Required confirmation token: {PRODUCTION_SEED_CONFIRM_TOKEN}",
    )
    p.add_argument(
        "--yes",
        action="store_true",
        help="Required final confirmation flag (non-interactive safety latch).",
    )
    return p


def _normalize_text(value: object) -> str:
    return " ".join(str(value or "").split())


def _conflicts(existing: dict, seed: dict) -> list[str]:
    diffs: list[str] = []
    # is_active must be True for runtime availability; existing False is a conflict requiring manual review.
    if bool(existing.get("is_active")) is not True:
        diffs.append("is_active")
    for field in ("display_name", "role_description", "access_scope"):
        if _normalize_text(existing.get(field)) != _normalize_text(seed.get(field)):
            diffs.append(field)
    return diffs


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    validate_confirmation(
        provided=bool(args.yes),
        token=args.confirm_production,
        expected_token=PRODUCTION_SEED_CONFIRM_TOKEN,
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

    inserted: list[str] = []
    skipped: list[str] = []
    engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.begin() as conn:
            current_db = conn.execute(text("SELECT current_database()")).scalar_one()
            if current_db != expected.db_name:
                fail("Connected database does not match expected production DB name.")
            if current_db in PROTECTED_DB_NAMES or current_db in KNOWN_STAGING_DB_NAMES:
                fail("Connected database is protected/staging. Refusing.")

            runtime_host = (url.host or "").strip()
            if runtime_host != expected.host or runtime_host in KNOWN_STAGING_HOSTS:
                fail("Database host identity check failed.")

            rev_rows = conn.execute(text("SELECT version_num FROM alembic_version")).fetchall()
            if len(rev_rows) != 1 or rev_rows[0][0] != DEFAULT_REQUIRED_ALEMBIC_REVISION:
                fail(
                    "Alembic revision check failed. Expected exactly one revision "
                    f"'{DEFAULT_REQUIRED_ALEMBIC_REVISION}'."
                )

            # Lock rows/space for target keys to make check+insert deterministic.
            conn.execute(text("LOCK TABLE agents IN SHARE ROW EXCLUSIVE MODE"))

            for seed in AGENT_SEEDS:
                existing = conn.execute(
                    text(
                        """
                        SELECT id, key, display_name, role_description, access_scope, is_active
                        FROM agents WHERE key=:k
                        """
                    ),
                    {"k": seed["key"]},
                ).mappings().fetchone()

                if existing is not None:
                    diffs = _conflicts(dict(existing), seed)
                    if diffs:
                        # No silent overwrite. Do not print existing values (may be sensitive in future).
                        fail(
                            "Existing agent config conflicts with expected definition for key "
                            f"'{seed['key']}'. Conflicting fields: {', '.join(diffs)}. "
                            "No changes applied."
                        )
                    skipped.append(seed["key"])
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
                        "after_json": json.dumps(
                            {**seed, "id": agent_id, "is_active": True, "environment": "production"}
                        ),
                        "correlation_id": str(uuid4()),
                    },
                )
                inserted.append(seed["key"])

            rows = conn.execute(
                text(
                    """
                    SELECT key, is_active FROM agents
                    WHERE key IN ('ran','char','racha')
                    ORDER BY key
                    """
                )
            ).fetchall()
            present = {r[0]: bool(r[1]) for r in rows}
            missing = sorted(list(EXPECTED_KEYS - set(present.keys())))
            inactive = sorted([k for k, v in present.items() if not v])
            if missing:
                fail(f"Post-seed verification failed; missing agents: {missing}")
            if inactive:
                fail(f"Post-seed verification failed; inactive agents: {inactive}")
    finally:
        engine.dispose()

    print("OK: Production agent seed completed (additive/idempotent).")
    print(f"database={mask_identifier(expected.db_name)}")
    print(f"host={mask_identifier(expected.host)}")
    print("environment=production")
    print(f"inserted={','.join(inserted) if inserted else '(none)'}")
    print(f"skipped={','.join(skipped) if skipped else '(none)'}")
    print("verified=char,racha,ran")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
