"""Phase B security patch tests: CSRF + Origin validation + CORS.

Uses the real PostgreSQL test DB via conftest fixtures (myosotis_usa_squad_test).
No production DB, no schema changes.
"""

from __future__ import annotations

import uuid

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.csrf import CSRF_PURPOSE_AUTHENTICATED, issue_csrf_token
from app.core.security import hash_password
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app
from app.core.security import hash_password
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app
from app.models.identity import AuditLog, SessionRecord, User
from app.core.database import get_db

ALLOWED_ORIGIN = "http://localhost:3000"
BAD_ORIGIN = "https://evil.example.com"


@pytest.fixture()
def client(test_engine):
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



def _create_user(db: Session, *, username: str, password: str, role: str = "owner", is_active: bool = True) -> User:
    if role == "owner" and is_active:
        existing_owner = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one_or_none()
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


def _get_pre_auth_csrf(client: TestClient) -> str:
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["header_name"] == AUTH_SECURITY_SETTINGS.csrf_header_name
    token = body["csrf_token"]
    assert isinstance(token, str) and token
    assert client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name) == token
    return token


def _login(client: TestClient, username: str, password: str):
    csrf = _get_pre_auth_csrf(client)
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={
            AUTH_SECURITY_SETTINGS.csrf_header_name: csrf,
            "Origin": ALLOWED_ORIGIN,
        },
    )


def _auth_headers(client: TestClient, origin: str = ALLOWED_ORIGIN) -> dict[str, str]:
    csrf = client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name)
    assert csrf
    return {AUTH_SECURITY_SETTINGS.csrf_header_name: csrf, "Origin": origin}


def test_csrf_endpoint_issues_pre_auth_token_and_cookie(client: TestClient) -> None:
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["header_name"] == "X-CSRF-Token"
    assert body["csrf_token"]
    cookie = resp.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name)
    assert cookie == body["csrf_token"]
    # no session cookie / no secret leakage
    assert AUTH_SECURITY_SETTINGS.session_cookie_name not in resp.cookies
    assert "session_token" not in str(body).lower()


def test_login_rejects_missing_origin_without_side_effects(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        user = _create_user(db, username="csrf_no_origin", password="Pass!12345")
        before_success = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_success"))
        before_failed = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_failed"))

    csrf = _get_pre_auth_csrf(client)
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "csrf_no_origin", "password": "Pass!12345"},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: csrf},  # no Origin
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Missing Origin header."
    assert AUTH_SECURITY_SETTINGS.session_cookie_name not in resp.cookies

    with Session(test_engine) as db:
        assert db.scalar(select(func.count()).select_from(SessionRecord).where(SessionRecord.user_id == user.id)) == 0
        after_success = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_success"))
        after_failed = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "auth.login_failed"))
        assert after_success == before_success
        assert after_failed == before_failed


def test_login_rejects_bad_origin(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_bad_origin", password="Pass!12345")

    csrf = _get_pre_auth_csrf(client)
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "csrf_bad_origin", "password": "Pass!12345"},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: csrf, "Origin": BAD_ORIGIN},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Origin is not allowed."
    assert AUTH_SECURITY_SETTINGS.session_cookie_name not in resp.cookies


def test_login_rejects_missing_csrf_token(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_missing", password="Pass!12345")

    # No /csrf call, no header, no cookie
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "csrf_missing", "password": "Pass!12345"},
        headers={"Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 403
    assert "CSRF" in resp.json()["detail"]


def test_login_rejects_csrf_header_cookie_mismatch(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_mismatch", password="Pass!12345")

    _get_pre_auth_csrf(client)  # sets cookie
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "csrf_mismatch", "password": "Pass!12345"},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: "wrong-token", "Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] in {"CSRF token mismatch.", "Invalid CSRF token."}


def test_login_rejects_authenticated_csrf_token_for_pre_auth_context(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_ctx", password="Pass!12345")

    # Token issued for authenticated purpose (random session id) must not work for login pre-auth.
    wrong_purpose = issue_csrf_token(purpose=CSRF_PURPOSE_AUTHENTICATED, session_id=uuid.uuid4())
    client.cookies.set(AUTH_SECURITY_SETTINGS.csrf_cookie_name, wrong_purpose, path="/")
    resp = client.post(
        "/api/v1/auth/login",
        json={"username": "csrf_ctx", "password": "Pass!12345"},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: wrong_purpose, "Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "CSRF token purpose mismatch."


def test_login_success_rotates_csrf_to_authenticated_context(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_rotate", password="Pass!12345")

    pre_auth = _get_pre_auth_csrf(client)
    resp = _login(client, "csrf_rotate", "Pass!12345")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["csrf_token"]
    assert body["csrf_token"] != pre_auth
    assert client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name) == body["csrf_token"]
    assert AUTH_SECURITY_SETTINGS.session_cookie_name in resp.cookies


def test_logout_rejects_missing_origin(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="logout_no_origin", password="Pass!12345")
    login_resp = _login(client, "logout_no_origin", "Pass!12345")
    assert login_resp.status_code == 200

    csrf = client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name)
    resp = client.post("/api/v1/auth/logout", headers={AUTH_SECURITY_SETTINGS.csrf_header_name: csrf})
    assert resp.status_code == 403
    assert resp.json()["detail"] == "Missing Origin header."
    # Session must still be valid (logout did not happen)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200


def test_logout_rejects_missing_csrf(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="logout_no_csrf", password="Pass!12345")
    assert _login(client, "logout_no_csrf", "Pass!12345").status_code == 200

    # Remove csrf cookie/header to simulate missing token.
    client.cookies.pop(AUTH_SECURITY_SETTINGS.csrf_cookie_name, None)
    resp = client.post("/api/v1/auth/logout", headers={"Origin": ALLOWED_ORIGIN})
    assert resp.status_code == 403
    assert "CSRF" in resp.json()["detail"]
    # session still active (cookie still present)
    # Re-fetch csrf won't help for /me but /me is GET; ensure session cookie still works.
    assert client.cookies.get(AUTH_SECURITY_SETTINGS.session_cookie_name)


def test_logout_rejects_pre_auth_csrf_token(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="logout_pre_csrf", password="Pass!12345")
    assert _login(client, "logout_pre_csrf", "Pass!12345").status_code == 200

    pre_auth = issue_csrf_token(purpose="pre_auth")
    client.cookies.set(AUTH_SECURITY_SETTINGS.csrf_cookie_name, pre_auth, path="/")
    resp = client.post(
        "/api/v1/auth/logout",
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: pre_auth, "Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "CSRF token purpose mismatch."
    # Session still valid
    assert client.get("/api/v1/auth/me").status_code == 200


def test_logout_rejects_csrf_token_bound_to_other_session(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="logout_other_sess", password="Pass!12345")
    assert _login(client, "logout_other_sess", "Pass!12345").status_code == 200

    # Token is validly signed but bound to a different session id.
    other_session_token = issue_csrf_token(purpose=CSRF_PURPOSE_AUTHENTICATED, session_id=uuid.uuid4())
    client.cookies.set(AUTH_SECURITY_SETTINGS.csrf_cookie_name, other_session_token, path="/")
    resp = client.post(
        "/api/v1/auth/logout",
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: other_session_token, "Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 403
    assert resp.json()["detail"] == "CSRF token session mismatch."
    # Session still valid
    assert client.get("/api/v1/auth/me").status_code == 200


def test_logout_success_rotates_to_pre_auth_csrf(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="logout_rotate", password="Pass!12345")
    login_resp = _login(client, "logout_rotate", "Pass!12345")
    assert login_resp.status_code == 200
    auth_csrf = login_resp.json()["csrf_token"]

    logout_resp = client.post("/api/v1/auth/logout", headers=_auth_headers(client))
    assert logout_resp.status_code == 200
    body = logout_resp.json()
    assert body["status"] == "ok"
    assert body["csrf_token"]
    assert body["csrf_token"] != auth_csrf
    assert client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name) == body["csrf_token"]


def test_cors_preflight_allows_explicit_origin_and_csrf_header(client: TestClient) -> None:
    resp = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-CSRF-Token",
        },
    )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN
    assert resp.headers.get("access-control-allow-credentials") == "true"
    allow_headers = (resp.headers.get("access-control-allow-headers") or "").lower()
    assert "x-csrf-token" in allow_headers
    assert "content-type" in allow_headers
    allow_methods = (resp.headers.get("access-control-allow-methods") or "").upper()
    assert "POST" in allow_methods


def test_cors_preflight_rejects_disallowed_origin(client: TestClient) -> None:
    resp = client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": BAD_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Content-Type, X-CSRF-Token",
        },
    )
    # Starlette CORSMiddleware returns 400 for disallowed preflight origin.
    assert resp.status_code in {400, 403}
    assert resp.headers.get("access-control-allow-origin") != BAD_ORIGIN
    assert resp.headers.get("access-control-allow-origin") != "*"
    assert resp.headers.get("access-control-allow-credentials") != "true" or resp.headers.get("access-control-allow-origin") != BAD_ORIGIN


def test_cors_no_wildcard_origin_configured() -> None:
    origins = get_settings().allowed_origins_list()
    assert origins
    assert "*" not in origins
    # middleware configured with same explicit list
    cors = None
    for m in app.user_middleware:
        if m.cls.__name__ == "CORSMiddleware":
            cors = m
            break
    assert cors is not None
    assert cors.kwargs.get("allow_origins") == origins
    assert cors.kwargs.get("allow_credentials") is True
    assert cors.kwargs.get("allow_origins") != ["*"]

def test_csrf_token_survives_process_restart_when_secret_is_stable(monkeypatch) -> None:
    # Regression: ephemeral per-process CSRF secret invalidated tokens after restart.
    from pydantic import SecretStr
    from app.core import csrf as csrfmod
    from app.core.config import get_settings

    monkeypatch.setenv("CSRF_SECRET_KEY", "test-csrf-secret-stable-1234567890")
    get_settings.cache_clear()
    try:
        settings2 = get_settings()
        monkeypatch.setattr(settings2, "csrf_secret_key", SecretStr("test-csrf-secret-stable-1234567890"))
        token = csrfmod.issue_csrf_token(purpose="pre_auth")
        payload = csrfmod._decode_token(token)
        assert payload.purpose == "pre_auth"

        # Simulate restart: clear settings cache and reset any ephemeral fallback.
        if hasattr(csrfmod._csrf_secret, "_ephemeral"):
            delattr(csrfmod._csrf_secret, "_ephemeral")
        get_settings.cache_clear()
        settings3 = get_settings()
        monkeypatch.setattr(settings3, "csrf_secret_key", SecretStr("test-csrf-secret-stable-1234567890"))
        payload2 = csrfmod._decode_token(token)
        assert payload2.purpose == "pre_auth"
        assert payload2.nonce == payload.nonce
    finally:
        get_settings.cache_clear()


def test_csrf_token_survives_restart_with_local_fallback(monkeypatch) -> None:
    # Local/dev fallback must be deterministic across restarts (not ephemeral random).
    from pydantic import SecretStr
    from app.core import csrf as csrfmod
    from app.core.config import get_settings

    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DB_NAME", "myosotis_usa_squad_test")
    monkeypatch.delenv("CSRF_SECRET_KEY", raising=False)
    monkeypatch.delenv("SESSION_SECRET_KEY", raising=False)
    get_settings.cache_clear()
    try:
        s1 = get_settings()
        monkeypatch.setattr(s1, "csrf_secret_key", SecretStr(""))
        monkeypatch.setattr(s1, "session_secret_key", SecretStr(""))
        monkeypatch.setattr(s1, "app_env", "local")
        monkeypatch.setattr(s1, "db_name", "myosotis_usa_squad_test")
        token = csrfmod.issue_csrf_token(purpose="pre_auth")
        csrfmod._decode_token(token)

        # Simulate restart
        if hasattr(csrfmod._csrf_secret, "_ephemeral"):
            delattr(csrfmod._csrf_secret, "_ephemeral")
        get_settings.cache_clear()
        s2 = get_settings()
        monkeypatch.setattr(s2, "csrf_secret_key", SecretStr(""))
        monkeypatch.setattr(s2, "session_secret_key", SecretStr(""))
        monkeypatch.setattr(s2, "app_env", "local")
        monkeypatch.setattr(s2, "db_name", "myosotis_usa_squad_test")
        payload = csrfmod._decode_token(token)
        assert payload.purpose == "pre_auth"
    finally:
        get_settings.cache_clear()

def test_authenticated_csrf_bootstrap_requires_session(client: TestClient) -> None:
    resp = client.get("/api/v1/auth/csrf/session")
    assert resp.status_code == 401
    assert AUTH_SECURITY_SETTINGS.csrf_cookie_name not in resp.cookies


def test_authenticated_csrf_bootstrap_returns_session_bound_token(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_boot", password="Pass!12345")
    login_resp = _login(client, "csrf_boot", "Pass!12345")
    assert login_resp.status_code == 200

    # Simulate reload: client loses in-memory token but keeps cookies.
    # (TestClient keeps cookies automatically.)
    resp = client.get("/api/v1/auth/csrf/session")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["header_name"] == "X-CSRF-Token"
    token = body["csrf_token"]
    assert isinstance(token, str) and token
    # Cookie and response body token must be identical (double-submit contract).
    assert resp.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name) == token

    # Token must be usable for authenticated mutation (logout) => proves purpose+session binding.
    logout = client.post(
        "/api/v1/auth/logout",
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: token, "Origin": ALLOWED_ORIGIN},
    )
    assert logout.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_authenticated_csrf_bootstrap_token_not_usable_for_other_session(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_boot_a", password="Pass!12345")
        _create_user(db, username="csrf_boot_b", password="Pass!12345", role="management")

    login_a = _login(client, "csrf_boot_a", "Pass!12345")
    assert login_a.status_code == 200
    token_a = client.get("/api/v1/auth/csrf/session").json()["csrf_token"]

    # Login as different user (session rotates client cookie context to user B).
    login_b = _login(client, "csrf_boot_b", "Pass!12345")
    assert login_b.status_code == 200
    # Try to logout user B using token bound to user A's old session.
    resp = client.post(
        "/api/v1/auth/logout",
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: token_a, "Origin": ALLOWED_ORIGIN},
    )
    assert resp.status_code == 403
    # User B session remains active.
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["username"] == "csrf_boot_b"


def test_pre_auth_csrf_endpoint_still_returns_pre_auth_token(client: TestClient, test_engine) -> None:
    with Session(test_engine) as db:
        _create_user(db, username="csrf_pre_still", password="Pass!12345")
    assert _login(client, "csrf_pre_still", "Pass!12345").status_code == 200
    # Existing endpoint remains pre-auth contract.
    resp = client.get("/api/v1/auth/csrf")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["csrf_token"]
    # Pre-auth token must not be accepted as authenticated logout token.
    resp2 = client.post(
        "/api/v1/auth/logout",
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: body["csrf_token"], "Origin": ALLOWED_ORIGIN},
    )
    assert resp2.status_code == 403
