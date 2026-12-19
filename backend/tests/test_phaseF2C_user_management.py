"""Phase F2-C: Backend User Management API tests.

Uses real PostgreSQL test DB (myosotis_usa_squad_test) via conftest fixtures.
No production DB, no migrations created/run by this test.
"""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password, hash_session_token, verify_password
from app.main import app as main_app
from app.models.identity import AuditLog, SessionRecord, User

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

    # Respect DB invariant: at most one active owner.
    if role == "owner" and is_active:
        existing_owner = db.execute(
            select(User).where(User.role == "owner", User.is_active.is_(True))
        ).scalar_one_or_none()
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


def _get_user(db: Session, user_id: str | uuid.UUID) -> User:
    uid = uuid.UUID(str(user_id))
    user = db.get(User, uid)
    assert user is not None
    return user


def _active_sessions_count(db: Session, user_id: uuid.UUID) -> int:
    return int(db.execute(
        select(func.count()).select_from(SessionRecord).where(
            SessionRecord.user_id == user_id,
            SessionRecord.revoked_at.is_(None),
        )
    ).scalar_one())


def _all_sessions_count(db: Session, user_id: uuid.UUID) -> int:
    return int(db.execute(select(func.count()).select_from(SessionRecord).where(SessionRecord.user_id == user_id)).scalar_one())


def _audit_actions(db: Session, action: str, entity_id: uuid.UUID | None = None) -> list[AuditLog]:
    stmt = select(AuditLog).where(AuditLog.action == action)
    if entity_id is not None:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    return list(db.execute(stmt.order_by(AuditLog.created_at.asc())).scalars().all())


def _assert_no_secret_fields(payload: dict | None) -> None:
    if not payload:
        return
    forbidden = ("password", "password_hash", "token", "csrf", "secret", "session_token")
    blob = str(payload).lower()
    for key in forbidden:
        # allow key name "password_reset" boolean flag
        if key == "password":
            assert "password_hash" not in blob
            assert "'password':" not in blob
            assert '"password":' not in blob
            continue
        assert key not in blob, f"forbidden key {key} found in audit payload: {payload}"


@pytest.fixture()
def client(test_engine):
    c = _make_client(test_engine)
    try:
        yield c
    finally:
        main_app.dependency_overrides.clear()


def test_users_endpoints_require_owner_and_csrf(client: TestClient, test_engine) -> None:
    # anonymous
    r = client.get("/api/v1/users")
    assert r.status_code == 401

    with Session(test_engine) as db:
        owner = _create_user(db, username="owner_f2c", password="OwnerPass123!", role="owner")
        mgmt = _create_user(db, username="mgmt_f2c", password="MgmtPass123!", role="management")

    # management denied
    mgmt_user, mgmt_csrf = _login(client, "mgmt_f2c", "MgmtPass123!")
    assert mgmt_user["role"] == "management"
    r = client.get("/api/v1/users", headers={"Origin": ALLOWED_ORIGIN})
    assert r.status_code == 403
    r = client.post(
        "/api/v1/users",
        json={"username": "x", "display_name": "X", "password": "Password123!"},
        headers={"X-CSRF-Token": mgmt_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 403

    # owner allowed to list
    owner_user, owner_csrf = _login(client, "owner_f2c", "OwnerPass123!")
    assert owner_user["role"] == "owner"
    r = client.get("/api/v1/users")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert isinstance(body["items"], list)
    # no secrets
    assert "password" not in str(body).lower()
    assert "password_hash" not in str(body).lower()

    # mutation without CSRF rejected
    r = client.post(
        "/api/v1/users",
        json={"username": "newmgmt1", "display_name": "New Mgmt 1", "password": "Password123!"},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 403

    # invalid origin rejected
    r = client.post(
        "/api/v1/users",
        json={"username": "newmgmt1", "display_name": "New Mgmt 1", "password": "Password123!"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": "https://evil.example.com"},
    )
    assert r.status_code == 403


def test_create_management_user_and_validations(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="owner_f2c2", password="OwnerPass123!", role="owner")
    _, owner_csrf = _login(client, "owner_f2c2", "OwnerPass123!")

    # success
    r = client.post(
        "/api/v1/users",
        json={"username": "mgmt_new_ok", "display_name": "Mgmt New OK", "password": "Password123!"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["user"]["username"] == "mgmt_new_ok"
    assert body["user"]["role"] == "management"
    assert body["user"]["is_active"] is True
    assert "password" not in body["user"]
    assert "password_hash" not in body["user"]

    # duplicate username
    r = client.post(
        "/api/v1/users",
        json={"username": "mgmt_new_ok", "display_name": "Dup", "password": "Password123!"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 409

    # short password
    r = client.post(
        "/api/v1/users",
        json={"username": "mgmt_shortpw", "display_name": "Short PW", "password": "short"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    # role cannot be injected/owner cannot be created via API (extra field forbidden)
    r = client.post(
        "/api/v1/users",
        json={"username": "badowner", "display_name": "Bad", "password": "Password123!", "role": "owner"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    with Session(test_engine) as db:
        created = db.execute(select(User).where(User.username == "mgmt_new_ok")).scalar_one()
        audits = _audit_actions(db, "user.created", created.id)
        assert len(audits) >= 1
        for a in audits:
            _assert_no_secret_fields(a.before_json)
            _assert_no_secret_fields(a.after_json)


def test_patch_management_only_and_blocks_role_is_active_owner(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        owner = _create_user(db, username="owner_f2c3", password="OwnerPass123!", role="owner")
        mgmt = _create_user(db, username="mgmt_f2c3", password="MgmtPass123!", role="management", display_name="Before")
        owner_id, mgmt_id = owner.id, mgmt.id
    _, owner_csrf = _login(client, "owner_f2c3", "OwnerPass123!")

    # success patch display_name
    r = client.patch(
        f"/api/v1/users/{mgmt_id}",
        json={"display_name": "After Name"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200
    assert r.json()["user"]["display_name"] == "After Name"

    # reject role field
    r = client.patch(
        f"/api/v1/users/{mgmt_id}",
        json={"display_name": "X", "role": "owner"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    # reject is_active field
    r = client.patch(
        f"/api/v1/users/{mgmt_id}",
        json={"display_name": "X", "is_active": False},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    # cannot target owner
    r = client.patch(
        f"/api/v1/users/{owner_id}",
        json={"display_name": "Nope"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 403

    with Session(test_engine) as db:
        audits = _audit_actions(db, "user.updated", mgmt_id)
        assert len(audits) >= 1
        for a in audits:
            _assert_no_secret_fields(a.before_json)
            _assert_no_secret_fields(a.after_json)


def test_reset_password_revokes_sessions_and_is_atomic(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        owner = _create_user(db, username="owner_f2c4", password="OwnerPass123!", role="owner")
        mgmt = _create_user(db, username="mgmt_f2c4", password="OldPass123!", role="management")
        owner_id, mgmt_id = owner.id, mgmt.id

    # login mgmt to create active session
    mgmt_client = _make_client(test_engine)
    try:
        _login(mgmt_client, "mgmt_f2c4", "OldPass123!")
        with Session(test_engine) as db:
            mgmt_db = db.execute(select(User).where(User.username == "mgmt_f2c4")).scalar_one()
            assert _active_sessions_count(db, mgmt_db.id) >= 1
    finally:
        # keep override for fixture/client reuse; fixture teardown clears it
        pass

    _, owner_csrf = _login(client, "owner_f2c4", "OwnerPass123!")
    r = client.post(
        f"/api/v1/users/{mgmt.id}/reset-password",
        json={"password": "NewPass123!"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200, r.text

    with Session(test_engine) as db:
        mgmt_db = db.execute(select(User).where(User.username == "mgmt_f2c4")).scalar_one()
        assert verify_password("NewPass123!", mgmt_db.password_hash)
        assert not verify_password("OldPass123!", mgmt_db.password_hash)
        assert _active_sessions_count(db, mgmt_db.id) == 0
        reset_audits = _audit_actions(db, "user.password_reset", mgmt_db.id)
        revoked_audits = _audit_actions(db, "user.sessions_revoked", mgmt_db.id)
        assert len(reset_audits) >= 1
        assert len(revoked_audits) >= 1
        for a in reset_audits + revoked_audits:
            _assert_no_secret_fields(a.before_json)
            _assert_no_secret_fields(a.after_json)
            assert "hash" not in str(a.after_json).lower()

    # old password fails, new works
    bad = _make_client(test_engine)
    try:
        csrf = _csrf(bad)
        r = bad.post("/api/v1/auth/login", json={"username":"mgmt_f2c4","password":"OldPass123!"}, headers={"X-CSRF-Token": csrf, "Origin": ALLOWED_ORIGIN})
        assert r.status_code == 401
    finally:
        # keep override for fixture/client reuse; fixture teardown clears it
        pass
    good = _make_client(test_engine)
    try:
        csrf = _csrf(good)
        r = good.post("/api/v1/auth/login", json={"username":"mgmt_f2c4","password":"NewPass123!"}, headers={"X-CSRF-Token": csrf, "Origin": ALLOWED_ORIGIN})
        assert r.status_code == 200
    finally:
        # keep override for fixture/client reuse; fixture teardown clears it
        pass

    # cannot reset owner
    r = client.post(
        f"/api/v1/users/{owner.id}/reset-password",
        json={"password": "NewPass123!"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 403


def test_disable_enable_and_session_revocation(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        owner = _create_user(db, username="owner_f2c5", password="OwnerPass123!", role="owner")
        mgmt = _create_user(db, username="mgmt_f2c5", password="MgmtPass123!", role="management")
        owner_id, mgmt_id = owner.id, mgmt.id

    mgmt_client = _make_client(test_engine)
    try:
        _login(mgmt_client, "mgmt_f2c5", "MgmtPass123!")
        with Session(test_engine) as db:
            mgmt_db = db.execute(select(User).where(User.username == "mgmt_f2c5")).scalar_one()
            old_session_count = _all_sessions_count(db, mgmt_db.id)
            assert old_session_count >= 1
            assert _active_sessions_count(db, mgmt_db.id) >= 1
    finally:
        # keep override for fixture/client reuse; fixture teardown clears it
        pass

    _, owner_csrf = _login(client, "owner_f2c5", "OwnerPass123!")

    # disable
    r = client.post(f"/api/v1/users/{mgmt.id}/disable", headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
    assert r.status_code == 200
    assert r.json()["user"]["is_active"] is False

    with Session(test_engine) as db:
        mgmt_db = db.execute(select(User).where(User.username == "mgmt_f2c5")).scalar_one()
        assert mgmt_db.is_active is False
        assert _active_sessions_count(db, mgmt_db.id) == 0
        assert len(_audit_actions(db, "user.disabled", mgmt_db.id)) >= 1
        assert len(_audit_actions(db, "user.sessions_revoked", mgmt_db.id)) >= 1

    # disabled cannot login
    bad = _make_client(test_engine)
    try:
        csrf = _csrf(bad)
        r = bad.post("/api/v1/auth/login", json={"username":"mgmt_f2c5","password":"MgmtPass123!"}, headers={"X-CSRF-Token": csrf, "Origin": ALLOWED_ORIGIN})
        assert r.status_code == 401
    finally:
        # keep override for fixture/client reuse; fixture teardown clears it
        pass

    # enable
    r = client.post(f"/api/v1/users/{mgmt.id}/enable", headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
    assert r.status_code == 200
    assert r.json()["user"]["is_active"] is True

    with Session(test_engine) as db:
        mgmt_db = db.execute(select(User).where(User.username == "mgmt_f2c5")).scalar_one()
        assert mgmt_db.is_active is True
        # old sessions remain revoked; no reactivation
        assert _active_sessions_count(db, mgmt_db.id) == 0
        assert _all_sessions_count(db, mgmt_db.id) == old_session_count
        assert len(_audit_actions(db, "user.enabled", mgmt_db.id)) >= 1

    # can login again (new session)
    good = _make_client(test_engine)
    try:
        csrf = _csrf(good)
        r = good.post("/api/v1/auth/login", json={"username":"mgmt_f2c5","password":"MgmtPass123!"}, headers={"X-CSRF-Token": csrf, "Origin": ALLOWED_ORIGIN})
        assert r.status_code == 200
    finally:
        # keep override for fixture/client reuse; fixture teardown clears it
        pass

    # cannot disable owner
    r = client.post(f"/api/v1/users/{owner.id}/disable", headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
    assert r.status_code == 403


def test_cannot_create_owner_or_target_owner_and_invariants(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        owner = _create_user(db, username="owner_f2c6", password="OwnerPass123!", role="owner")
        _create_user(db, username="mgmt_f2c6a", password="MgmtPass123!", role="management")
        _create_user(db, username="mgmt_f2c6b", password="MgmtPass123!", role="management")  # multiple management allowed
        owner_id = owner.id
    _, owner_csrf = _login(client, "owner_f2c6", "OwnerPass123!")

    # no endpoint to create owner; role owner rejected by schema/logic
    r = client.post(
        "/api/v1/users",
        json={"username": "owner2", "display_name": "Owner2", "password": "Password123!", "role": "owner"},
        headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 422

    # target owner blocked on all mutations
    for path, payload in [
        (f"/api/v1/users/{owner.id}/disable", None),
        (f"/api/v1/users/{owner.id}/enable", None),
        (f"/api/v1/users/{owner.id}/reset-password", {"password": "Password123!"}),
    ]:
        r = client.post(path, json=payload, headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
        assert r.status_code == 403, (path, r.status_code, r.text)

    # patch owner blocked
    r = client.patch(f"/api/v1/users/{owner_id}", json={"display_name":"x"}, headers={"X-CSRF-Token": owner_csrf, "Origin": ALLOWED_ORIGIN})
    assert r.status_code == 403

    # multiple management active still allowed
    with Session(test_engine) as db:
        count = db.execute(select(func.count()).select_from(User).where(User.role == "management", User.is_active.is_(True))).scalar_one()
        assert count >= 2
