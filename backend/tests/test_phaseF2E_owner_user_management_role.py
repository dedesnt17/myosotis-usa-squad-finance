"""Phase F2E: Owner account management (role selection/change) on existing user management API.

Uses disposable PostgreSQL test DB per project guard (conftest enforces).
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password
from app.main import app as main_app
from app.models.identity import AuditLog, User

ALLOWED_ORIGIN = "http://localhost:3000"


def _make_client(test_engine):
    def override_get_db():
        db = Session(test_engine)
        try:
            yield db
        finally:
            db.close()

    main_app.dependency_overrides[get_db] = override_get_db
    return TestClient(main_app, base_url="http://testserver")


def _csrf(client: TestClient) -> str:
    r = client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    token = r.json()["csrf_token"]
    assert token
    return token


def _login(client: TestClient, username: str, password: str):
    csrf = _csrf(client)
    r = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={"X-CSRF-Token": csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    return body["user"], body["csrf_token"]


def _create_user(db: Session, *, username: str, password: str, role: str, display_name: str | None = None, is_active: bool = True) -> User:
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing is not None:
        existing.role = role
        existing.is_active = is_active
        existing.password_hash = hash_password(password)
        existing.display_name = display_name or username
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing

    if role == "owner" and is_active:
        existing_owner = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one_or_none()
        if existing_owner is not None:
            existing_owner.username = username
            existing_owner.password_hash = hash_password(password)
            existing_owner.display_name = display_name or username
            existing_owner.is_active = True
            db.add(existing_owner)
            db.commit()
            db.refresh(existing_owner)
            return existing_owner

    user = User(
        id=uuid.uuid4(),
        username=username,
        password_hash=hash_password(password),
        display_name=display_name or username,
        role=role,
        is_active=is_active,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _audit_actions(db: Session, action: str, entity_id: uuid.UUID | None = None) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.action == action)
    if entity_id is not None:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    return list(db.execute(stmt.order_by(AuditLog.created_at.asc())).scalars().all())


def _assert_no_secret_fields(payload: dict | None) -> None:
    if not payload:
        return
    blob = str(payload).lower()
    for key in ("password_hash", "session_token", "token", "csrf", "secret"):
        assert key not in blob, f"forbidden key {key} found in audit payload: {payload}"
    assert "'password':" not in blob
    assert '"password":' not in blob


@pytest.fixture()
def client(test_engine):
    c = _make_client(test_engine)
    try:
        yield c
    finally:
        main_app.dependency_overrides.clear()


def test_owner_can_create_management_user_with_role(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="owner_f2e1", password="OwnerPass123!", role="owner")
    _, owner_csrf = _login(client, "owner_f2e1", "OwnerPass123!")

    r = client.post(
        "/api/v1/users",
        json={"username": "mgmt_f2e1", "display_name": "Mgmt F2E", "password": "Password123!", "role": "management"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["username"] == "mgmt_f2e1"
    assert body["user"]["role"] == "management"
    assert body["user"]["is_active"] is True
    assert "password" not in body["user"]
    assert "password_hash" not in str(body).lower()

    with Session(test_engine) as db:
        created = db.execute(select(User).where(User.username == "mgmt_f2e1")).scalar_one()
        audits = _audit_actions(db, "user.created", created.id)
        assert len(audits) >= 1
        for a in audits:
            _assert_no_secret_fields(a.before_json)
            _assert_no_secret_fields(a.after_json)


def test_management_cannot_create_user(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="owner_f2e2", password="OwnerPass123!", role="owner")
        _create_user(db, username="mgmt_f2e2", password="MgmtPass123!", role="management")
    _, mgmt_csrf = _login(client, "mgmt_f2e2", "MgmtPass123!")

    r = client.post(
        "/api/v1/users",
        json={"username": "newx", "display_name": "New X", "password": "Password123!", "role": "management"},
        headers={"X-CSRF-Token": mgmt_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 403


def test_invalid_role_and_second_owner_rejected(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="owner_f2e3", password="OwnerPass123!", role="owner")
    _, owner_csrf = _login(client, "owner_f2e3", "OwnerPass123!")

    # invalid role
    r = client.post(
        "/api/v1/users",
        json={"username": "badrole1", "display_name": "Bad Role", "password": "Password123!", "role": "admin"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    # owner role cannot be created
    r = client.post(
        "/api/v1/users",
        json={"username": "owner2", "display_name": "Owner2", "password": "Password123!", "role": "owner"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    # DB invariant still holds: only one active owner
    with Session(test_engine) as db:
        owners = db.execute(select(func.count()).select_from(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one()
        assert int(owners) == 1


def test_duplicate_username_rejected(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="owner_f2e4", password="OwnerPass123!", role="owner")
        _create_user(db, username="mgmt_f2e4dup", password="MgmtPass123!", role="management")
    _, owner_csrf = _login(client, "owner_f2e4", "OwnerPass123!")

    r = client.post(
        "/api/v1/users",
        json={"username": "mgmt_f2e4dup", "display_name": "Dup", "password": "Password123!", "role": "management"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 409


def test_owner_can_change_role_and_audit_logged(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="owner_f2e5", password="OwnerPass123!", role="owner")
        mgmt = _create_user(db, username="mgmt_f2e5", password="MgmtPass123!", role="management", display_name="Before")
        mgmt_id = mgmt.id
    _, owner_csrf = _login(client, "owner_f2e5", "OwnerPass123!")

    # Change role (management -> management is valid no-op? service returns no-op; here we test explicit role update path)
    r = client.patch(
        f"/api/v1/users/{mgmt_id}",
        json={"role": "management"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "management"

    # Change display name + role in one request (name changes, role same) -> name update recorded
    r = client.patch(
        f"/api/v1/users/{mgmt_id}",
        json={"display_name": "After Name", "role": "management"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200
    assert r.json()["user"]["display_name"] == "After Name"
    assert r.json()["user"]["role"] == "management"

    # Invalid role change rejected
    r = client.patch(
        f"/api/v1/users/{mgmt_id}",
        json={"role": "owner"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    # Cannot target owner
    with Session(test_engine) as db:
        owner = db.execute(select(User).where(User.username == "owner_f2e5")).scalar_one()
        owner_id = owner.id
    r = client.patch(
        f"/api/v1/users/{owner_id}",
        json={"role": "management"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 403

    with Session(test_engine) as db:
        audits = _audit_actions(db, "user.updated", mgmt_id)
        assert len(audits) >= 1
        for a in audits:
            _assert_no_secret_fields(a.before_json)
            _assert_no_secret_fields(a.after_json)


def test_owner_cannot_lock_self_or_escalate_owner_role(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        owner = _create_user(db, username="owner_f2e6", password="OwnerPass123!", role="owner")
        owner_id = owner.id
    _, owner_csrf = _login(client, "owner_f2e6", "OwnerPass123!")

    # cannot disable self/owner
    r = client.post(f"/api/v1/users/{owner_id}/disable", headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
    assert r.status_code == 403

    # cannot reset own password via user management endpoint
    r = client.post(f"/api/v1/users/{owner_id}/reset-password", json={"password": "Password123!"}, headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
    assert r.status_code == 403

    # cannot change own role/display_name via this endpoint (self-protection)
    r = client.patch(f"/api/v1/users/{owner_id}", json={"display_name": "x"}, headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
    assert r.status_code == 403
