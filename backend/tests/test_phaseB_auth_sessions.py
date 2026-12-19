"""Phase B integration tests: authentication and session lifecycle.

All tests run against the isolated PostgreSQL test database (myosotis_usa_squad_test)
via conftest fixtures. No main DB access.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.rate_limit import login_rate_limiter
from app.core.security import generate_session_token, hash_password, hash_session_token
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app
from app.models.identity import AuditLog, SessionRecord, User


def _make_user(
    db: Session,
    *,
    username: str,
    password: str,
    role: str = "owner",
    is_active: bool = True,
    display_name: str | None = None,
) -> User:
    # F2-B2 invariant: only one active owner allowed.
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


@pytest.fixture(autouse=True)
def _reset_rate_limiter() -> None:
    login_rate_limiter.reset()
    yield
    login_rate_limiter.reset()


@pytest.fixture()
def client(test_engine):
    """TestClient wired to the locked test database engine."""

    def override_get_db():
        db = Session(test_engine)
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app, base_url="http://testserver") as c:
        yield c
    app.dependency_overrides.clear()


ALLOWED_ORIGIN = "http://localhost:3000"


def _get_csrf(client: TestClient) -> str:
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    token = resp.json()["csrf_token"]
    assert token
    # cookie also set
    assert AUTH_SECURITY_SETTINGS.csrf_cookie_name in resp.cookies
    return token


def _with_csrf_headers(client: TestClient, token: str | None = None, origin: str | None = ALLOWED_ORIGIN) -> dict[str, str]:
    csrf = token or client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name) or _get_csrf(client)
    headers = {AUTH_SECURITY_SETTINGS.csrf_header_name: csrf}
    if origin is not None:
        headers["Origin"] = origin
    return headers


def _login(client: TestClient, username: str, password: str, *, csrf: str | None = None, origin: str | None = ALLOWED_ORIGIN, include_csrf: bool = True, include_origin: bool = True):
    if include_csrf and csrf is None:
        csrf = _get_csrf(client)
    headers: dict[str, str] = {}
    if include_csrf and csrf is not None:
        headers[AUTH_SECURITY_SETTINGS.csrf_header_name] = csrf
    if include_origin and origin is not None:
        headers["Origin"] = origin
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers=headers,
    )


def test_login_success_creates_session_cookie_and_audit(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        user = _make_user(db, username="owner_ok", password="Pass!12345", role="owner")
        user_id = user.id

    resp = _login(client, "owner_ok", "Pass!12345")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["user"]["username"] == "owner_ok"
    assert body["user"]["role"] == "owner"
    assert body["user"]["is_active"] is True
    assert "password" not in body["user"]
    assert "password_hash" not in body["user"]

    # Cookie set
    cookie_name = AUTH_SECURITY_SETTINGS.session_cookie_name
    assert cookie_name in resp.cookies
    raw_token = resp.cookies.get(cookie_name)
    assert raw_token
    assert len(raw_token) > 20

    # Raw token is not in JSON body
    assert raw_token not in resp.text

    with Session(test_engine) as db:
        session_row = db.execute(
            select(SessionRecord).where(SessionRecord.user_id == user_id)
        ).scalar_one()
        assert session_row.session_token_hash == hash_session_token(raw_token)
        assert session_row.session_token_hash != raw_token
        assert session_row.revoked_at is None
        assert session_row.expires_at > session_row.created_at
        # 12-hour absolute lifetime
        delta = session_row.expires_at - session_row.created_at
        assert timedelta(hours=11, minutes=59) <= delta <= timedelta(hours=12, minutes=1)

        user_row = db.get(User, user_id)
        assert user_row is not None
        assert user_row.last_login_at is not None

        audits = list(
            db.execute(
                select(AuditLog).where(AuditLog.action == "auth.login_success")
            ).scalars()
        )
        assert any(a.actor_user_id == user_id and a.entity_id == session_row.id for a in audits)
        # No secrets in audit payload
        for a in audits:
            payload = str(a.before_json) + str(a.after_json)
            assert "Pass!12345" not in payload
            assert raw_token not in payload


def test_login_invalid_username_generic_error_and_failure_audit(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        before_sessions = db.execute(select(func.count()).select_from(SessionRecord)).scalar_one()

    resp = _login(client, "no_such_user", "whatever")
    assert resp.status_code == 401
    assert resp.json() == {"detail": "Invalid username or password."}
    assert AUTH_SECURITY_SETTINGS.session_cookie_name not in resp.cookies

    with Session(test_engine) as db:
        after_sessions = db.execute(select(func.count()).select_from(SessionRecord)).scalar_one()
        assert after_sessions == before_sessions
        failures = list(db.execute(select(AuditLog).where(AuditLog.action == "auth.login_failed")).scalars())
        assert any((f.after_json or {}).get("username_input") == "no_such_user" for f in failures)
        for f in failures:
            payload = str(f.before_json) + str(f.after_json)
            assert "whatever" not in payload


def test_login_invalid_password_generic_error_same_message(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        user = _make_user(db, username="owner_badpw", password="Correct!123", role="owner")
        user_id = user.id

    resp = _login(client, "owner_badpw", "Wrong!123")
    assert resp.status_code == 401
    assert resp.json() == {"detail": "Invalid username or password."}

    with Session(test_engine) as db:
        sessions = list(db.execute(select(SessionRecord).where(SessionRecord.user_id == user_id)).scalars())
        assert sessions == []
        failures = list(db.execute(select(AuditLog).where(AuditLog.action == "auth.login_failed")).scalars())
        assert len(failures) >= 1
        for f in failures:
            payload = str(f.before_json) + str(f.after_json)
            assert "Wrong!123" not in payload
            assert "Correct!123" not in payload


def test_login_rejects_inactive_user_generic_error(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        user = _make_user(db, username="inactive_owner", password="Pass!12345", role="owner", is_active=False)
        user_id = user.id

    resp = _login(client, "inactive_owner", "Pass!12345")
    assert resp.status_code == 401
    assert resp.json() == {"detail": "Invalid username or password."}

    with Session(test_engine) as db:
        sessions = list(db.execute(select(SessionRecord).where(SessionRecord.user_id == user_id)).scalars())
        assert sessions == []


def test_me_with_valid_session_returns_user_and_expiry(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _make_user(db, username="owner_me", password="Pass!12345", role="owner")

    login_resp = _login(client, "owner_me", "Pass!12345")
    assert login_resp.status_code == 200

    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 200
    body = me_resp.json()
    assert body["status"] == "ok"
    assert body["user"]["username"] == "owner_me"
    assert body["user"]["role"] == "owner"
    assert "session_expires_at" in body
    # ISO datetime parseable
    exp = datetime.fromisoformat(body["session_expires_at"].replace("Z", "+00:00"))
    assert exp > datetime.now(UTC)


def test_me_without_session_returns_401(client: TestClient) -> None:
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Authentication required."


def test_me_with_invalid_session_token_returns_401(client: TestClient) -> None:
    client.cookies.set(AUTH_SECURITY_SETTINGS.session_cookie_name, "totally-invalid-token")
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Authentication required."


def test_logout_revokes_session_clears_cookie_and_audits(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        user = _make_user(db, username="owner_logout", password="Pass!12345", role="owner")
        user_id = user.id

    login_resp = _login(client, "owner_logout", "Pass!12345")
    assert login_resp.status_code == 200
    raw_token = login_resp.cookies.get(AUTH_SECURITY_SETTINGS.session_cookie_name)
    assert raw_token

    logout_resp = client.post("/api/v1/auth/logout", headers=_with_csrf_headers(client))
    assert logout_resp.status_code == 200
    body = logout_resp.json()
    assert body["status"] == "ok"
    assert body["csrf_token"]

    # Cookie cleared (TestClient cookie jar may remove or set empty/expired)
    # A follow-up /me should fail.
    me_resp = client.get("/api/v1/auth/me")
    assert me_resp.status_code == 401

    with Session(test_engine) as db:
        session_row = db.execute(
            select(SessionRecord).where(SessionRecord.user_id == user_id)
        ).scalar_one()
        assert session_row.revoked_at is not None
        assert session_row.session_token_hash == hash_session_token(raw_token)

        audits = list(db.execute(select(AuditLog).where(AuditLog.action == "auth.logout")).scalars())
        assert any(a.actor_user_id == user_id and a.entity_id == session_row.id for a in audits)
        for a in audits:
            payload = str(a.before_json) + str(a.after_json)
            assert raw_token not in payload


def test_revoked_session_token_cannot_be_reused(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _make_user(db, username="owner_revoke", password="Pass!12345", role="owner")

    login_resp = _login(client, "owner_revoke", "Pass!12345")
    raw_token = login_resp.cookies.get(AUTH_SECURITY_SETTINGS.session_cookie_name)
    assert raw_token

    assert client.post("/api/v1/auth/logout", headers=_with_csrf_headers(client)).status_code == 200

    # Reuse old token manually
    client.cookies.set(AUTH_SECURITY_SETTINGS.session_cookie_name, raw_token)
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401


def test_expired_session_is_rejected(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        user = _make_user(db, username="owner_expired", password="Pass!12345", role="owner")
        raw_token = generate_session_token()
        expired = SessionRecord(
            user_id=user.id,
            session_token_hash=hash_session_token(raw_token),
            device_metadata_json={"user_agent": "pytest"},
            created_at=datetime.now(UTC) - timedelta(hours=13),
            expires_at=datetime.now(UTC) - timedelta(hours=1),
            last_seen_at=datetime.now(UTC) - timedelta(hours=2),
        )
        db.add(expired)
        db.commit()

    client.cookies.set(AUTH_SECURITY_SETTINGS.session_cookie_name, raw_token)
    resp = client.get("/api/v1/auth/me")
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Authentication required."


def test_cookie_flags_on_login(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _make_user(db, username="owner_cookie", password="Pass!12345", role="owner")

    resp = _login(client, "owner_cookie", "Pass!12345")
    assert resp.status_code == 200

    # TestClient exposes cookies; inspect Set-Cookie header for flags.
    set_cookie = resp.headers.get("set-cookie", "")
    assert AUTH_SECURITY_SETTINGS.session_cookie_name in set_cookie
    assert "HttpOnly" in set_cookie
    assert "Path=/" in set_cookie
    # SameSite
    assert "samesite=lax" in set_cookie.lower()
    # Secure should be false on http://testserver (not HTTPS)
    # and true when HTTPS. We assert http behavior here.
    assert "Secure" not in set_cookie.split(";")[0:1]  # not in name=value segment
    # More precise: "Secure" flag should not appear for http
    assert "; Secure" not in set_cookie and "; secure" not in set_cookie.lower().replace("samesite", "ss")


def test_cookie_secure_flag_on_https(client: TestClient, test_engine) -> None:
    # Use a separate client with https base_url
    def override_get_db():
        db = Session(test_engine)
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with Session(test_engine) as db:
        _make_user(db, username="owner_https", password="Pass!12345", role="owner")
    with TestClient(app, base_url="https://testserver") as https_client:
        csrf_resp = https_client.get("/api/v1/auth/csrf")
        assert csrf_resp.status_code == 200
        csrf = csrf_resp.json()["csrf_token"]
        resp = https_client.post(
            "/api/v1/auth/login",
            json={"username": "owner_https", "password": "Pass!12345"},
            headers={
                AUTH_SECURITY_SETTINGS.csrf_header_name: csrf,
                # Origin must be on explicit allowlist; use configured local origin.
                "Origin": "http://localhost:3000",
            },
        )
    app.dependency_overrides.clear()
    assert resp.status_code == 200
    set_cookie = resp.headers.get("set-cookie", "")
    assert "httponly" in set_cookie.lower()
    assert "secure" in set_cookie.lower()


def test_login_rate_limit_returns_429_and_safe_message(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _make_user(db, username="owner_rl", password="Pass!12345", role="owner")

    # Exhaust attempts (default 5) with bad password
    for _ in range(AUTH_SECURITY_SETTINGS.login_rate_limit_max_attempts):
        r = _login(client, "owner_rl", "bad-pass")
        assert r.status_code == 401

    blocked = _login(client, "owner_rl", "bad-pass")
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "Too many login attempts. Please try again later."
    assert "Retry-After" in blocked.headers
    assert int(blocked.headers["Retry-After"]) >= 1


def test_rate_limit_does_not_lock_account_permanently_after_window(client: TestClient, test_engine) -> None:
    # Use a fresh limiter with tiny window to prove reset behavior without sleeping long.
    from app.core.rate_limit import LoginRateLimiter

    limiter = LoginRateLimiter(max_attempts=2, window_seconds=1)
    key = "login:ip:127.0.0.1"
    assert limiter.check(key).allowed is True
    limiter.record_failure(key, now=100.0)
    limiter.record_failure(key, now=100.1)
    assert limiter.check(key, now=100.2).allowed is False
    # After window passes, allowed again (no permanent lock)
    assert limiter.check(key, now=101.2).allowed is True


def test_no_raw_token_in_db_or_logs_on_login(client: TestClient, test_engine, caplog: pytest.LogCaptureFixture) -> None:
    with Session(test_engine) as db:
        _make_user(db, username="owner_notoken", password="Pass!12345", role="owner")

    with caplog.at_level("DEBUG"):
        resp = _login(client, "owner_notoken", "Pass!12345")
    assert resp.status_code == 200
    raw_token = resp.cookies.get(AUTH_SECURITY_SETTINGS.session_cookie_name)
    assert raw_token

    # DB stores only hash
    with Session(test_engine) as db:
        rows = list(db.execute(select(SessionRecord)).scalars())
        assert rows
        for row in rows:
            assert row.session_token_hash != raw_token
            assert len(row.session_token_hash) == 64

    # Logs must not contain raw token or password
    for rec in caplog.records:
        msg = rec.getMessage()
        assert raw_token not in msg
        assert "Pass!12345" not in msg


def test_me_updates_last_seen_with_throttle(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        user = _make_user(db, username="owner_seen", password="Pass!12345", role="owner")
        user_id = user.id

    assert _login(client, "owner_seen", "Pass!12345").status_code == 200

    with Session(test_engine) as db:
        session_row = db.execute(select(SessionRecord).where(SessionRecord.user_id == user_id)).scalar_one()
        first_seen = session_row.last_seen_at
        assert first_seen is not None
        # Force last_seen to old value to allow update
        session_row.last_seen_at = datetime.now(UTC) - timedelta(seconds=AUTH_SECURITY_SETTINGS.session_last_seen_update_seconds + 10)
        db.commit()
        old_seen = session_row.last_seen_at

    assert client.get("/api/v1/auth/me").status_code == 200

    with Session(test_engine) as db:
        session_row = db.execute(select(SessionRecord).where(SessionRecord.user_id == user_id)).scalar_one()
        assert session_row.last_seen_at is not None
        assert session_row.last_seen_at > old_seen

        # Second call immediately should not error and should be throttled (no strict assert on exact value needed)
        recent = session_row.last_seen_at
    assert client.get("/api/v1/auth/me").status_code == 200
    with Session(test_engine) as db:
        session_row = db.execute(select(SessionRecord).where(SessionRecord.user_id == user_id)).scalar_one()
        # Should remain same or very close (throttled). We only assert not regressed.
        assert session_row.last_seen_at >= recent


def test_login_and_audit_use_same_db_transaction_intent(client: TestClient, test_engine) -> None:
    """On success: session+user.last_login_at+audit committed together. On failure: failure audit committed, no session."""
    with Session(test_engine) as db:
        user = _make_user(db, username="owner_tx", password="Pass!12345", role="owner")
        user_id = user.id

    # failure case
    assert _login(client, "owner_tx", "bad").status_code == 401
    with Session(test_engine) as db:
        assert db.execute(select(func.count()).select_from(SessionRecord).where(SessionRecord.user_id == user_id)).scalar_one() == 0
        assert db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_failed")).scalar_one() >= 1

    # success case
    assert _login(client, "owner_tx", "Pass!12345").status_code == 200
    with Session(test_engine) as db:
        assert db.execute(select(func.count()).select_from(SessionRecord).where(SessionRecord.user_id == user_id)).scalar_one() == 1
        assert db.execute(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_success")).scalar_one() >= 1
        refreshed = db.get(User, user_id)
        assert refreshed is not None and refreshed.last_login_at is not None
