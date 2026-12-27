"""Auth endpoints (Phase B): login, logout, me + CSRF token."""

from __future__ import annotations

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.core.csrf import (
    CSRF_PURPOSE_AUTHENTICATED,
    CSRF_PURPOSE_PRE_AUTH,
    clear_csrf_cookie,
    issue_csrf_token,
    set_csrf_cookie,
    validate_origin_and_csrf,
)
from app.core.database import get_db
from app.core.rate_limit import login_rate_limiter, password_change_rate_limiter
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.models.identity import SessionRecord, User
from app.schemas.auth import ChangePasswordRequest, ChangePasswordResponse, CsrfTokenResponse, LoginRequest, LoginResponse, LogoutResponse, MeResponse, UserPublic
from app.api.authz import require_owner
from app.api.deps import get_current_session_and_user
from app.services.auth_service import (
    GENERIC_LOGIN_ERROR,
    SESSION_INVALID_ERROR,
    AuthenticationError,
    CurrentPasswordInvalidError,
    PasswordChangeError,
    change_own_password,
    get_current_user_for_session,
    get_session_by_raw_token,
    login as auth_login,
    revoke_session,
    touch_session_last_seen,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _client_ip(request: Request) -> str:
    # Trusted proxy handling is not configured in Phase B; use direct client address.
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def _cookie_secure(request: Request) -> bool:
    return bool(
        AUTH_SECURITY_SETTINGS.session_cookie_secure_in_https
        and request.url.scheme == "https"
    )


def _set_session_cookie(response: Response, request: Request, raw_token: str) -> None:
    max_age = AUTH_SECURITY_SETTINGS.session_absolute_ttl_hours * 3600
    response.set_cookie(
        key=AUTH_SECURITY_SETTINGS.session_cookie_name,
        value=raw_token,
        max_age=max_age,
        expires=max_age,
        path=AUTH_SECURITY_SETTINGS.session_cookie_path,
        secure=_cookie_secure(request),
        httponly=True,
        samesite=AUTH_SECURITY_SETTINGS.session_cookie_samesite,
    )


def _clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        key=AUTH_SECURITY_SETTINGS.session_cookie_name,
        path=AUTH_SECURITY_SETTINGS.session_cookie_path,
        secure=_cookie_secure(request),
        httponly=True,
        samesite=AUTH_SECURITY_SETTINGS.session_cookie_samesite,
    )


def _require_authenticated_session(request: Request, db: Session) -> tuple[SessionRecord, User, str]:
    raw_token = request.cookies.get(AUTH_SECURITY_SETTINGS.session_cookie_name)
    if not raw_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SESSION_INVALID_ERROR)
    session = get_session_by_raw_token(db, raw_token=raw_token)
    if session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SESSION_INVALID_ERROR)
    user = get_current_user_for_session(db, session=session)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=SESSION_INVALID_ERROR)
    return session, user, raw_token


@router.get("/csrf", response_model=CsrfTokenResponse)
def get_csrf_token(request: Request, response: Response) -> CsrfTokenResponse:
    """Issue pre-auth CSRF token (double-submit cookie + response body)."""
    token = issue_csrf_token(purpose=CSRF_PURPOSE_PRE_AUTH)
    set_csrf_cookie(response, request, token)
    return CsrfTokenResponse(
        csrf_token=token,
        header_name=AUTH_SECURITY_SETTINGS.csrf_header_name,
    )


@router.post("/login", response_model=LoginResponse)
def login_endpoint(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LoginResponse:
    # Validate Origin + CSRF before any auth side effects.
    validate_origin_and_csrf(request, expected_purpose=CSRF_PURPOSE_PRE_AUTH)

    # Basic abuse protection. Keyed by client IP to avoid account-existence oracle.
    ip = _client_ip(request)
    decision = login_rate_limiter.check(f"login:ip:{ip}")
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )

    correlation_id = uuid4()
    request.state.correlation_id = correlation_id
    device_metadata = {
        "user_agent": (request.headers.get("user-agent") or "")[:256] or None,
        "ip": ip,
    }

    try:
        result = auth_login(
            db,
            username=payload.username,
            password=payload.password,
            source_channel="web",
            correlation_id=correlation_id,
            device_metadata=device_metadata,
        )
    except AuthenticationError:
        # Record failure for rate limiting only after invalid attempt result.
        login_rate_limiter.record_failure(f"login:ip:{ip}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=GENERIC_LOGIN_ERROR,
        )

    _set_session_cookie(response, request, result.raw_session_token)
    # Rotate CSRF token to authenticated-session context after successful login.
    auth_csrf = issue_csrf_token(
        purpose=CSRF_PURPOSE_AUTHENTICATED,
        session_id=result.session.id,
    )
    set_csrf_cookie(response, request, auth_csrf)
    return LoginResponse(
        status="ok",
        user=UserPublic.model_validate(result.user),
        csrf_token=auth_csrf,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout_endpoint(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> LogoutResponse:
    # Validate Origin before any DB lookup/mutation side effects.
    from app.core.csrf import validate_origin
    validate_origin(request)

    # Resolve session to know authenticated session context, but do not mutate last_seen.
    session_record, user, _raw_token = _require_authenticated_session(request, db)
    # Validate CSRF bound to current authenticated session before mutation.
    from app.core.csrf import validate_csrf
    validate_csrf(
        request,
        expected_purpose=CSRF_PURPOSE_AUTHENTICATED,
        current_session_id=session_record.id,
    )

    correlation_id = getattr(request.state, "correlation_id", uuid4())
    revoke_session(
        db,
        session=session_record,
        source_channel="web",
        correlation_id=correlation_id,
        reason="logout",
        actor_user_id=user.id,
    )
    _clear_session_cookie(response, request)
    # Rotate to fresh pre-auth CSRF token for next login flow.
    pre_auth_csrf = issue_csrf_token(purpose=CSRF_PURPOSE_PRE_AUTH)
    set_csrf_cookie(response, request, pre_auth_csrf)
    return LogoutResponse(status="ok", csrf_token=pre_auth_csrf)


@router.get("/csrf/session", response_model=CsrfTokenResponse)
def get_authenticated_csrf_token(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> CsrfTokenResponse:
    """Issue authenticated CSRF token for an existing session (reload/bootstrap).

    Requires a valid authenticated session. Does not create/rotate sessions.
    Returns the same token in cookie + body for cross-origin frontend bootstrap.
    """
    session_record, _user, _raw_token = _require_authenticated_session(request, db)
    token = issue_csrf_token(
        purpose=CSRF_PURPOSE_AUTHENTICATED,
        session_id=session_record.id,
    )
    set_csrf_cookie(response, request, token)
    return CsrfTokenResponse(
        csrf_token=token,
        header_name=AUTH_SECURITY_SETTINGS.csrf_header_name,
    )


@router.get("/me", response_model=MeResponse)
def me_endpoint(
    request: Request,
    db: Session = Depends(get_db),
) -> MeResponse:
    session_record, user, _raw_token = _require_authenticated_session(request, db)
    changed = touch_session_last_seen(db, session=session_record)
    if changed:
        db.commit()
        db.refresh(session_record)
    request.state.auth_session_id = session_record.id
    request.state.auth_user_id = user.id
    request.state.correlation_id = getattr(request.state, "correlation_id", uuid4())
    return MeResponse(
        status="ok",
        user=UserPublic.model_validate(user),
        session_expires_at=session_record.expires_at,
    )


@router.post("/change-password", response_model=ChangePasswordResponse)
def change_password_endpoint(
    payload: ChangePasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _owner: User = Depends(require_owner()),
) -> ChangePasswordResponse:
    """Owner-only: change own password. Keeps current session, revokes other sessions."""
    session_record, user = current
    validate_origin_and_csrf(
        request,
        expected_purpose=CSRF_PURPOSE_AUTHENTICATED,
        current_session_id=session_record.id,
    )
    correlation_id = getattr(request.state, "correlation_id", uuid4())
    request.state.correlation_id = correlation_id

    limiter_key = f"change-password:user:{user.id}"
    decision = password_change_rate_limiter.check(limiter_key)
    if not decision.allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password change attempts. Please try again later.",
            headers={"Retry-After": str(decision.retry_after_seconds)},
        )

    try:
        change_own_password(
            db,
            user=user,
            current_session=session_record,
            current_password=payload.current_password,
            new_password=payload.new_password,
            source_channel="web",
            correlation_id=correlation_id,
        )
    except CurrentPasswordInvalidError as e:
        # Atomic check+record closes check/record race under concurrent requests.
        failure_decision = password_change_rate_limiter.check_and_record_failure(limiter_key)
        if not failure_decision.allowed:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many password change attempts. Please try again later.",
                headers={"Retry-After": str(failure_decision.retry_after_seconds)},
            )
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except PasswordChangeError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except Exception:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Password change failed.")

    return ChangePasswordResponse(status="ok", message="Password updated successfully.")
