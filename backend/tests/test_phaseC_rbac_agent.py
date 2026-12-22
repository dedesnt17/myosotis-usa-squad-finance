"""Phase C RBAC + Agent Permission Enforcement tests.

Uses real PostgreSQL test DB (myosotis_usa_squad_test) via conftest fixtures.
No production DB, no schema/migration changes.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.authz import require_permission
from app.core.agent_permissions import AgentAction, AgentDataScope
from app.core.database import get_db
from app.core.permissions import Permission
from app.core.security import hash_password
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app as main_app
from app.services import finance_service
from app.models.identity import Agent, AuditLog, SessionRecord, User
from app.services.authorization_service import (
    AuthorizationError,
    authorize_agent_action,
    authorize_agent_scope,
    authorize_agent_tool,
    authorize_char_transaction_draft_payload,
    authorize_owner_only_action,
    filter_payload_fields,
    require_user_permission,
)

ALLOWED_ORIGIN = "http://localhost:3000"


def _ensure_role_user(db: Session, *, role: str, username: str, password: str = "Pass!12345", is_active: bool = True) -> User:
    """Create a user for a role, reusing existing one to respect DB role constraints (e.g. single active management)."""
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing is not None:
        existing.role = role
        existing.is_active = is_active
        existing.password_hash = hash_password(password)
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    if role == "management" and is_active:
        existing_mgmt = db.execute(
            select(User).where(User.role == "management", User.is_active.is_(True))
        ).scalar_one_or_none()
        if existing_mgmt is not None:
            existing_mgmt.username = username
            existing_mgmt.password_hash = hash_password(password)
            existing_mgmt.display_name = username
            existing_mgmt.is_active = True
            db.add(existing_mgmt)
            db.commit()
            db.refresh(existing_mgmt)
            return existing_mgmt

    # F2-B2 invariant: only one active owner allowed.
    if role == "owner" and is_active:
        existing_owner = db.execute(
            select(User).where(User.role == "owner", User.is_active.is_(True))
        ).scalar_one_or_none()
        if existing_owner is not None:
            existing_owner.username = username
            existing_owner.password_hash = hash_password(password)
            existing_owner.display_name = username
            existing_owner.is_active = True
            db.add(existing_owner)
            db.commit()
            db.refresh(existing_owner)
            return existing_owner

    user = User(
        id=uuid.uuid4(),
        username=username,
        password_hash=hash_password(password),
        display_name=username,
        role=role,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _create_user(
    db: Session,
    *,
    username: str,
    password: str = "Pass!12345",
    role: str = "owner",
    is_active: bool = True,
) -> User:
    return _ensure_role_user(db, role=role, username=username, password=password, is_active=is_active)


def _ensure_agent(db: Session, *, key: str, access_scope: str, is_active: bool = True) -> Agent:
    agent = db.execute(select(Agent).where(Agent.key == key)).scalar_one_or_none()
    if agent is None:
        agent = Agent(
            id=uuid.uuid4(),
            key=key,
            display_name=key.capitalize(),
            role_description=f"{key} test agent",
            access_scope=access_scope,
            is_active=is_active,
        )
        db.add(agent)
    else:
        agent.access_scope = access_scope
        agent.is_active = is_active
        db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


def _seed_agents(db: Session) -> None:
    _ensure_agent(db, key="ran", access_scope="content_draft_only", is_active=True)
    _ensure_agent(db, key="char", access_scope="finance_draft_only", is_active=True)
    _ensure_agent(db, key="racha", access_scope="finance_readonly", is_active=True)


def _make_client(test_engine) -> TestClient:
    def override_get_db():
        db = Session(test_engine)
        try:
            yield db
        finally:
            db.close()

    main_app.dependency_overrides[get_db] = override_get_db
    return TestClient(main_app, base_url="http://testserver")


def _get_pre_auth_csrf(client: TestClient) -> str:
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    token = resp.json()["csrf_token"]
    assert token
    return token


def _login(client: TestClient, username: str, password: str = "Pass!12345"):
    csrf = _get_pre_auth_csrf(client)
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: csrf, "Origin": ALLOWED_ORIGIN},
    )


def _auth_headers(client: TestClient) -> dict[str, str]:
    csrf = client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name)
    assert csrf
    return {AUTH_SECURITY_SETTINGS.csrf_header_name: csrf, "Origin": ALLOWED_ORIGIN}


def test_owner_can_access_owner_only_permission_via_service(test_engine) -> None:
    with Session(test_engine) as db:
        owner = _create_user(db, username="owner_rbac_ok", role="owner")
        result = require_user_permission(
            db,
            actor_user=owner,
            permission=Permission.SETTINGS_MANAGE,
            request=None,
            entity_type="test",
        )
        assert result.id == owner.id


def test_management_can_access_executive_dashboard_only_aggregate(test_engine) -> None:
    client = _make_client(test_engine)
    try:
        with Session(test_engine) as db:
            _create_user(db, username="mgmt_dash", role="management")
        login = _login(client, "mgmt_dash")
        assert login.status_code == 200

        resp = client.get("/api/v1/dashboard/executive")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "ok"
        assert body["dashboard"] == "executive"
        assert body["access"] == "aggregate_read_only"
        # Aggregate values come from POSTED journals only; no fake numbers.
        with Session(test_engine) as db:
            expected = finance_service.compute_cashflow_summary_aggregate(db)
        assert body["widgets"]["total_saldo"]["value"] == str(expected["total_cash_and_cash_equivalents"])
        assert body["widgets"]["pemasukan"]["value"] == str(expected["total_income"])
        assert body["widgets"]["pengeluaran"]["value"] == str(expected["total_expense"])
        assert body["widgets"]["cashflow"]["value"] == str(expected["net_cashflow"])
        assert body["widgets"]["total_saldo"]["currency"] == "IDR"
        # Aggregate-only: no transaction-level detail is exposed to Management.
        assert body["widgets"]["pending_approvals"]["items"] == []
        assert body["widgets"]["budget_vs_actual"]["items"] == []
        assert body["widgets"]["ai_team_status"]["items"] == []
        assert body["widgets"]["recent_activities"]["items"] == []
    finally:
        main_app.dependency_overrides.clear()


def test_owner_can_access_executive_dashboard(test_engine) -> None:
    client = _make_client(test_engine)
    try:
        with Session(test_engine) as db:
            _create_user(db, username="owner_dash", role="owner")
        assert _login(client, "owner_dash").status_code == 200
        resp = client.get("/api/v1/dashboard/executive")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"
    finally:
        main_app.dependency_overrides.clear()


def test_management_denied_for_sensitive_endpoints_directly(test_engine) -> None:
    """Management may read finance (approved) but must be denied for owner-sensitive endpoints."""
    probe = APIRouter(prefix="/_test_rbac")

    @probe.get("/finance-raw")
    def _finance_raw(_user=Depends(require_permission(Permission.FINANCE_RAW_READ))):
        return {"ok": True}

    @probe.get("/finance-approve")
    def _finance_approve(_user=Depends(require_permission(Permission.FINANCE_APPROVE))):
        return {"ok": True}

    @probe.get("/finance-config")
    def _finance_config(_user=Depends(require_permission(Permission.FINANCE_CONFIG_MANAGE))):
        return {"ok": True}

    @probe.get("/ai-usage")
    def _ai_usage(_user=Depends(require_permission(Permission.AI_USAGE_READ))):
        return {"ok": True}

    @probe.get("/settings")
    def _settings(_user=Depends(require_permission(Permission.SETTINGS_MANAGE))):
        return {"ok": True}

    @probe.get("/ai-command")
    def _ai_command(_user=Depends(require_permission(Permission.AI_COMMAND_EXECUTE))):
        return {"ok": True}

    main_app.include_router(probe)
    client = _make_client(test_engine)
    try:
        with Session(test_engine) as db:
            existing = db.execute(select(User).where(User.username == "mgmt_denied2")).scalar_one_or_none()
            if not existing:
                _create_user(db, username="mgmt_denied2", role="management")
        assert _login(client, "mgmt_denied2").status_code == 200

        # Approved read-only finance access
        resp = client.get("/_test_rbac/finance-raw")
        assert resp.status_code == 200, resp.text
        assert resp.json() == {"ok": True}

        # Still denied for mutation/approval/config/sensitive owner endpoints
        for path in ["/_test_rbac/finance-approve", "/_test_rbac/finance-config", "/_test_rbac/ai-usage", "/_test_rbac/settings", "/_test_rbac/ai-command"]:
            resp = client.get(path)
            assert resp.status_code == 403, path
            assert resp.json()["detail"] == "Forbidden."
    finally:
        # remove temporary routes to avoid cross-test pollution
        main_app.router.routes = [r for r in main_app.router.routes if not getattr(r, "path", "").startswith("/_test_rbac")]
        main_app.dependency_overrides.clear()


def test_unknown_role_is_denied_and_audited(test_engine) -> None:
    with Session(test_engine) as db:
        user = _create_user(db, username="unknown_role_user", role="management")
        # Defensive check: authorization must deny unknown role values even if they appear.
        # Use a detached/simple object to avoid ORM autoflush persisting an invalid role string.
        from types import SimpleNamespace
        fake_user = SimpleNamespace(id=user.id, role="auditor", is_active=True)
        before = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.access_denied.role_unknown"))
        with pytest.raises(AuthorizationError):
            require_user_permission(db, actor_user=fake_user, permission=Permission.DASHBOARD_EXECUTIVE_READ)  # type: ignore[arg-type]
        after = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.access_denied.role_unknown"))
        assert int(after) == int(before) + 1
        event = db.execute(select(AuditLog).where(AuditLog.action == "auth.access_denied.role_unknown").order_by(AuditLog.created_at.desc())).scalars().first()
        assert event is not None
        assert event.after_json["reason"] == "unknown_missing_or_inactive_role"


def test_inactive_user_denied_by_authorization_service(test_engine) -> None:
    with Session(test_engine) as db:
        user = _create_user(db, username="inactive_owner_rbac", role="owner", is_active=False)
        with pytest.raises(AuthorizationError):
            require_user_permission(db, actor_user=user, permission=Permission.DASHBOARD_EXECUTIVE_READ)


def test_ran_cannot_access_finance_and_cannot_publish(test_engine) -> None:
    with Session(test_engine) as db:
        _seed_agents(db)
        with pytest.raises(AuthorizationError):
            authorize_agent_scope(db, agent_key="ran", scope=AgentDataScope.TRANSACTIONS)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="ran", action=AgentAction.FINANCE_DATA_READ)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="ran", action=AgentAction.CONTENT_PUBLISH)
        with pytest.raises(AuthorizationError):
            authorize_agent_tool(db, agent_key="ran", tool_name="finance.read_transactions")

        # allowed
        authorize_agent_action(db, agent_key="ran", action=AgentAction.CONTENT_DRAFT_CREATE)
        authorize_agent_scope(db, agent_key="ran", scope=AgentDataScope.CONTENT_DRAFTS)


def test_char_can_create_draft_with_whitelist_only(test_engine) -> None:
    with Session(test_engine) as db:
        _seed_agents(db)
        payload = {
            "transaction_type": "expense",
            "direction": "out",
            "amount_idr": "150000.00",
            "currency": "IDR",
            "description": "Beli perlengkapan",
        }
        filtered = authorize_char_transaction_draft_payload(db, agent_key="char", payload=payload)
        assert filtered == payload


def test_char_cannot_approve_post_or_use_forbidden_fields(test_engine) -> None:
    with Session(test_engine) as db:
        _seed_agents(db)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_APPROVE)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_POST)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_REVERSE)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_LEDGER_WRITE)

        with pytest.raises(AuthorizationError):
            authorize_char_transaction_draft_payload(
                db,
                agent_key="char",
                payload={
                    "transaction_type": "expense",
                    "amount_idr": "1000.00",
                    "status": "approved",  # forbidden
                },
            )

        with pytest.raises(AuthorizationError):
            authorize_char_transaction_draft_payload(
                db,
                agent_key="char",
                payload={
                    "transaction_type": "expense",
                    "amount_idr": "1000.00",
                    "unknown_hacker_field": "x",
                },
            )


def test_racha_can_read_and_create_report_but_cannot_mutate_finance(test_engine) -> None:
    with Session(test_engine) as db:
        _seed_agents(db)
        authorize_agent_action(db, agent_key="racha", action=AgentAction.FINANCE_READ)
        authorize_agent_action(db, agent_key="racha", action=AgentAction.REPORT_CREATE)
        authorize_agent_scope(db, agent_key="racha", scope=AgentDataScope.FINANCIAL_SUMMARIES)

        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="racha", action=AgentAction.FINANCE_MUTATE)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="racha", action=AgentAction.FINANCE_APPROVE)
        with pytest.raises(AuthorizationError):
            authorize_agent_tool(db, agent_key="racha", tool_name="finance_draft.create_transaction")


def test_unknown_agent_denied(test_engine) -> None:
    with Session(test_engine) as db:
        _seed_agents(db)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="unknown_bot", action=AgentAction.CONTENT_DRAFT_CREATE)


def test_direct_service_invocation_cannot_bypass_policy(test_engine) -> None:
    """No API dependency involved; direct service calls must still enforce policy."""
    with Session(test_engine) as db:
        mgmt = _create_user(db, username="mgmt_direct", role="management")
        _seed_agents(db)

        # Approved policy: management has read-only finance access.
        require_user_permission(db, actor_user=mgmt, permission=Permission.FINANCE_RAW_READ)

        # But management still cannot bypass mutation/approval policy.
        with pytest.raises(AuthorizationError):
            require_user_permission(db, actor_user=mgmt, permission=Permission.FINANCE_APPROVE)

        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="ran", action=AgentAction.FINANCE_DATA_READ)

        with pytest.raises(AuthorizationError):
            authorize_char_transaction_draft_payload(
                db,
                agent_key="char",
                payload={"transaction_type": "income", "approved_by_user_id": str(mgmt.id)},
            )


def test_audit_records_permission_denial(test_engine) -> None:
    with Session(test_engine) as db:
        mgmt = _create_user(db, username="mgmt_audit_deny", role="management")
        before = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.access_denied.permission"))
        with pytest.raises(AuthorizationError):
            require_user_permission(db, actor_user=mgmt, permission=Permission.FINANCE_APPROVE)
        after = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.access_denied.permission"))
        assert int(after) == int(before) + 1

        row = db.execute(
            select(AuditLog).where(AuditLog.action == "auth.access_denied.permission").order_by(AuditLog.created_at.desc())
        ).scalars().first()
        assert row is not None
        assert row.actor_user_id == mgmt.id
        assert row.after_json["permission"] == "finance.approve"
        assert row.after_json["role"] == "management"

