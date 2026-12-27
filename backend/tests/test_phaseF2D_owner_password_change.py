"""Phase F2-D: Owner self-service password change tests.

SAFETY:
- Skipped by default because default conftest is bound to shared test DB and truncates.
- Run only on a separately approved disposable test DB/harness.
"""

from __future__ import annotations

import os
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password, verify_password
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app as main_app
from app.models.identity import AuditLog, SessionRecord, User

if os.environ.get("MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS") != "1":
    pytest.skip(
        "Skipped by default: shared test DB is unsafe (conftest truncates). "
        "Prepare/run only on a separately approved disposable DB.",
        allow_module_level=True,
    )

ALLOWED_ORIGIN = "http://localhost:3000"
BAD_ORIGIN = "https://evil.example.com"


def _client(test_engine):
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
    return r.json()["csrf_token"]


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    token = _csrf(client)
    r = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: token, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200, r.text
    return {
        AUTH_SECURITY_SETTINGS.csrf_header_name: client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name),
        "Origin": ALLOWED_ORIGIN,
    }


def _create_user(db: Session, *, username: str, password: str, role: str, is_active: bool = True) -> User:
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        existing.password_hash = hash_password(password)
        existing.role = role
        existing.is_active = is_active
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing
    user = User(id=uuid.uuid4(), username=username, display_name=username, role=role, password_hash=hash_password(password), is_active=is_active)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _active_sessions(db: Session, user_id) -> list[SessionRecord]:
    return list(db.execute(select(SessionRecord).where(SessionRecord.user_id == user_id, SessionRecord.revoked_at.is_(None))).scalars().all())


def _no_secret_fields(obj) -> bool:
    blob = str(obj).lower()
    for bad in ["password", "password_hash", "session_token", "csrf_secret", "secret_key"]:
        if bad == "password":
            # allow no password field/value leaks; field name "password_changed" is not a secret
            if '"password":' in blob or "'password':" in blob:
                return False
        elif bad in blob:
            return False
    return True


def test_owner_can_change_own_password_and_other_sessions_revoked(test_engine):
    client = _client(test_engine)
    other = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _create_user(db, username="owner_pw_self", password="OldPass123!", role="owner")
            owner_id = owner.id

        headers = _login(client, "owner_pw_self", "OldPass123!")
        _login(other, "owner_pw_self", "OldPass123!")  # other active session
        with Session(test_engine) as db:
            sessions = _active_sessions(db, owner_id)
            assert len(sessions) >= 2

        r = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "OldPass123!", "new_password": "NewPass123!"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "ok"
        assert body["message"]
        # No secret values/fields leaked in response (generic wording is allowed).
        body_text = str(body).lower()
        for forbidden in ["oldpass123!", "newpass123!", "password_hash", "session_token", "csrf", "secret", "token"]:
            assert forbidden not in body_text
        assert "current_password" not in body
        assert "new_password" not in body

        with Session(test_engine) as db:
            owner_db = db.get(User, owner_id)
            assert verify_password("NewPass123!", owner_db.password_hash)
            assert not verify_password("OldPass123!", owner_db.password_hash)
            active = _active_sessions(db, owner_id)
            assert len(active) == 1  # only current session remains

            audits = list(db.execute(select(AuditLog).where(AuditLog.entity_id == owner_id, AuditLog.action == "user.password_changed_self")).scalars().all())
            assert len(audits) >= 1
            for a in audits:
                assert _no_secret_fields(a.before_json)
                assert _no_secret_fields(a.after_json)

        # current session still works
        me = client.get("/api/v1/auth/me")
        assert me.status_code == 200

        # old password fails login, new works
        bad = _client(test_engine)
        bad_csrf = _csrf(bad)
        r = bad.post("/api/v1/auth/login", json={"username": "owner_pw_self", "password": "OldPass123!"}, headers={AUTH_SECURITY_SETTINGS.csrf_header_name: bad_csrf, "Origin": ALLOWED_ORIGIN})
        assert r.status_code == 401
        good = _client(test_engine)
        good_csrf = _csrf(good)
        r = good.post("/api/v1/auth/login", json={"username": "owner_pw_self", "password": "NewPass123!"}, headers={AUTH_SECURITY_SETTINGS.csrf_header_name: good_csrf, "Origin": ALLOWED_ORIGIN})
        assert r.status_code == 200
    finally:
        main_app.dependency_overrides.clear()


def test_owner_change_password_rejects_wrong_current_password(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            _create_user(db, username="owner_pw_wrong", password="OldPass123!", role="owner")
        headers = _login(client, "owner_pw_wrong", "OldPass123!")
        r = client.post("/api/v1/auth/change-password", json={"current_password": "WrongPass!", "new_password": "NewPass123!"}, headers=headers)
        assert r.status_code == 400
        with Session(test_engine) as db:
            owner = db.execute(select(User).where(User.username == "owner_pw_wrong")).scalar_one()
            assert verify_password("OldPass123!", owner.password_hash)
    finally:
        main_app.dependency_overrides.clear()


def test_owner_change_password_rejects_same_password(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            _create_user(db, username="owner_pw_same", password="SamePass123!", role="owner")
        headers = _login(client, "owner_pw_same", "SamePass123!")
        r = client.post("/api/v1/auth/change-password", json={"current_password": "SamePass123!", "new_password": "SamePass123!"}, headers=headers)
        assert r.status_code == 400
    finally:
        main_app.dependency_overrides.clear()


def test_owner_change_password_rejects_invalid_new_password(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            _create_user(db, username="owner_pw_short", password="OldPass123!", role="owner")
        headers = _login(client, "owner_pw_short", "OldPass123!")
        r = client.post("/api/v1/auth/change-password", json={"current_password": "OldPass123!", "new_password": "short"}, headers=headers)
        assert r.status_code == 422
    finally:
        main_app.dependency_overrides.clear()


def test_owner_change_password_requires_csrf_and_origin(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            _create_user(db, username="owner_pw_csrf", password="OldPass123!", role="owner")
        _login(client, "owner_pw_csrf", "OldPass123!")
        # missing CSRF/origin
        r = client.post("/api/v1/auth/change-password", json={"current_password": "OldPass123!", "new_password": "NewPass123!"})
        assert r.status_code == 403
        # bad origin
        csrf = client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name)
        r = client.post("/api/v1/auth/change-password", json={"current_password": "OldPass123!", "new_password": "NewPass123!"}, headers={AUTH_SECURITY_SETTINGS.csrf_header_name: csrf, "Origin": BAD_ORIGIN})
        assert r.status_code == 403
    finally:
        main_app.dependency_overrides.clear()


def test_management_cannot_use_owner_change_password_endpoint(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            _create_user(db, username="mgmt_pw_denied", password="MgmtPass123!", role="management")
        headers = _login(client, "mgmt_pw_denied", "MgmtPass123!")
        r = client.post("/api/v1/auth/change-password", json={"current_password": "MgmtPass123!", "new_password": "NewPass123!"}, headers=headers)
        assert r.status_code == 403
        with Session(test_engine) as db:
            mgmt = db.execute(select(User).where(User.username == "mgmt_pw_denied")).scalar_one()
            assert verify_password("MgmtPass123!", mgmt.password_hash)
    finally:
        main_app.dependency_overrides.clear()

def test_change_password_rate_limit_blocks_after_5_wrong_attempts_and_returns_429(test_engine):
    from app.core.rate_limit import password_change_rate_limiter

    client = _client(test_engine)
    try:
        password_change_rate_limiter.reset()
        with Session(test_engine) as db:
            owner = _create_user(db, username="owner_pw_rl", password="OldPass123!", role="owner")
            owner_id = owner.id
        headers = _login(client, "owner_pw_rl", "OldPass123!")

        for i in range(5):
            r = client.post(
                "/api/v1/auth/change-password",
                json={"current_password": f"WrongPass{i}!", "new_password": "NewPass123!"},
                headers=headers,
            )
            assert r.status_code == 400, (i, r.text)

        r = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "WrongPass6!", "new_password": "NewPass123!"},
            headers=headers,
        )
        assert r.status_code == 429
        assert "Retry-After" in r.headers

        # password was never changed
        with Session(test_engine) as db:
            owner_db = db.get(User, owner_id)
            assert verify_password("OldPass123!", owner_db.password_hash)
    finally:
        password_change_rate_limiter.reset()
        main_app.dependency_overrides.clear()


def test_change_password_rate_limit_allows_correct_password_when_not_limited(test_engine):
    from app.core.rate_limit import password_change_rate_limiter

    client = _client(test_engine)
    try:
        password_change_rate_limiter.reset()
        with Session(test_engine) as db:
            owner = _create_user(db, username="owner_pw_rl_ok", password="OldPass123!", role="owner")
            owner_id = owner.id
        headers = _login(client, "owner_pw_rl_ok", "OldPass123!")

        # a few wrong attempts below limit
        for i in range(2):
            r = client.post(
                "/api/v1/auth/change-password",
                json={"current_password": f"WrongPass{i}!", "new_password": "NewPass123!"},
                headers=headers,
            )
            assert r.status_code == 400

        # correct current password still succeeds before limit
        r = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "OldPass123!", "new_password": "NewPass123!"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        with Session(test_engine) as db:
            owner_db = db.get(User, owner_id)
            assert verify_password("NewPass123!", owner_db.password_hash)
    finally:
        password_change_rate_limiter.reset()
        main_app.dependency_overrides.clear()


def test_change_password_rate_limit_window_resets(test_engine):
    from app.core.rate_limit import password_change_rate_limiter

    client = _client(test_engine)
    try:
        password_change_rate_limiter.reset()
        with Session(test_engine) as db:
            owner = _create_user(db, username="owner_pw_rl_win", password="OldPass123!", role="owner")
            owner_id = owner.id
        headers = _login(client, "owner_pw_rl_win", "OldPass123!")

        for i in range(5):
            r = client.post(
                "/api/v1/auth/change-password",
                json={"current_password": f"WrongPass{i}!", "new_password": "NewPass123!"},
                headers=headers,
            )
            assert r.status_code == 400

        r = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "WrongPassX!", "new_password": "NewPass123!"},
            headers=headers,
        )
        assert r.status_code == 429

        # simulate window reset (no DB touch; in-memory limiter only)
        password_change_rate_limiter.reset()

        r = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "OldPass123!", "new_password": "NewPass123!"},
            headers=headers,
        )
        assert r.status_code == 200, r.text
        with Session(test_engine) as db:
            owner_db = db.get(User, owner_id)
            assert verify_password("NewPass123!", owner_db.password_hash)
    finally:
        password_change_rate_limiter.reset()
        main_app.dependency_overrides.clear()
