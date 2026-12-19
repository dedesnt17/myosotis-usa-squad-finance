"""CSRF token and Origin validation helpers (Phase B security patch).

Design:
- Signed double-submit cookie pattern.
- CSRF token value is random (non-secret) and sent in cookie + X-CSRF-Token header.
- Signature is HMAC-SHA256 over "{nonce}.{issued_at}.{expires_at}.{purpose}.{subject}".
- subject = "anon" for pre-auth, or session UUID for authenticated session context.
- Backend verifies signature, expiry, purpose, session binding, and cookie/header match.
- No session raw token or secret is exposed to frontend.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException, Request, status

from app.core.config import get_settings
from app.core.security_settings import AUTH_SECURITY_SETTINGS

CSRF_PURPOSE_PRE_AUTH = "pre_auth"
CSRF_PURPOSE_AUTHENTICATED = "authenticated"
CSRF_PURPOSES = {CSRF_PURPOSE_PRE_AUTH, CSRF_PURPOSE_AUTHENTICATED}


class CsrfError(HTTPException):
    def __init__(self, detail: str = "CSRF validation failed.") -> None:
        super().__init__(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


class OriginValidationError(HTTPException):
    def __init__(self, detail: str = "Origin validation failed.") -> None:
        super().__init__(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


@dataclass(frozen=True)
class CsrfTokenPayload:
    nonce: str
    issued_at: int
    expires_at: int
    purpose: str
    subject: str  # "anon" for pre-auth, session UUID string for authenticated

    def signing_message(self) -> bytes:
        return (
            f"{self.nonce}.{self.issued_at}.{self.expires_at}.{self.purpose}.{self.subject}"
        ).encode("utf-8")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def _csrf_secret() -> bytes:
    settings = get_settings()
    secret = settings.get_csrf_secret()
    if not secret:
        # Local/dev fallback only: deterministic across restarts for same env+db.
        # This prevents CSRF invalidation on restart when secrets are not configured.
        # Production/staging must configure SESSION_SECRET_KEY or CSRF_SECRET_KEY.
        if settings.app_env in {"local", "test"}:
            secret = hashlib.sha256(
                f"myosotis-local-dev-csrf|{settings.app_env}|{settings.db_name}".encode("utf-8")
            ).hexdigest()
        else:
            # Fail closed outside local/test if no secret is configured.
            raise CsrfError("CSRF secret is not configured.")
    return secret.encode("utf-8")


def _normalize_origin(origin: str) -> str:
    raw = origin.strip()
    if not raw:
        raise OriginValidationError("Invalid Origin header.")
    parts = urlsplit(raw)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise OriginValidationError("Invalid Origin header.")
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        # Origin should not contain path/query/fragment.
        raise OriginValidationError("Invalid Origin header.")
    if parts.username or parts.password:
        raise OriginValidationError("Invalid Origin header.")
    scheme = parts.scheme.lower()
    hostname = (parts.hostname or "").lower()
    if not hostname:
        raise OriginValidationError("Invalid Origin header.")
    port = parts.port
    default_port = 443 if scheme == "https" else 80
    netloc = f"{hostname}:{port}" if port and port != default_port else hostname
    return f"{scheme}://{netloc}"


def get_allowed_origins() -> set[str]:
    settings = get_settings()
    origins = settings.allowed_origins_list()
    if not origins:
        # Safe default for local development; explicit and non-wildcard.
        origins = [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ]
    normalized: set[str] = set()
    for origin in origins:
        normalized.add(_normalize_origin(origin))
    return normalized


def validate_origin(request: Request) -> str:
    """Validate Origin header against explicit allowlist. Default deny."""
    origin = request.headers.get("origin")
    if origin is None:
        # Default deny for mutation requests (this helper is used on mutations only).
        raise OriginValidationError("Missing Origin header.")
    try:
        normalized = _normalize_origin(origin)
    except OriginValidationError:
        # Do not leak allowlist details.
        raise
    allowed = get_allowed_origins()
    if normalized not in allowed:
        raise OriginValidationError("Origin is not allowed.")
    return normalized


def _sign_payload(payload: CsrfTokenPayload) -> str:
    digest = hmac.new(_csrf_secret(), payload.signing_message(), hashlib.sha256).digest()
    return _b64url_encode(digest)


def _encode_token(payload: CsrfTokenPayload) -> str:
    body = {
        "n": payload.nonce,
        "iat": payload.issued_at,
        "exp": payload.expires_at,
        "p": payload.purpose,
        "s": payload.subject,
    }
    body_b64 = _b64url_encode(json.dumps(body, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    sig = _sign_payload(payload)
    return f"{body_b64}.{sig}"


def _decode_token(token: str) -> CsrfTokenPayload:
    if not isinstance(token, str) or not token or "." not in token:
        raise CsrfError("Invalid CSRF token.")
    body_b64, sig = token.rsplit(".", 1)
    if not body_b64 or not sig:
        raise CsrfError("Invalid CSRF token.")
    try:
        raw = _b64url_decode(body_b64)
        data: dict[str, Any] = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise CsrfError("Invalid CSRF token.") from exc

    nonce = data.get("n")
    iat = data.get("iat")
    exp = data.get("exp")
    purpose = data.get("p")
    subject = data.get("s")
    if not isinstance(nonce, str) or len(nonce) < 16:
        raise CsrfError("Invalid CSRF token.")
    if not isinstance(iat, int) or not isinstance(exp, int):
        raise CsrfError("Invalid CSRF token.")
    if not isinstance(purpose, str) or purpose not in CSRF_PURPOSES:
        raise CsrfError("Invalid CSRF token.")
    if not isinstance(subject, str) or not subject:
        raise CsrfError("Invalid CSRF token.")

    payload = CsrfTokenPayload(
        nonce=nonce,
        issued_at=iat,
        expires_at=exp,
        purpose=purpose,
        subject=subject,
    )
    expected_sig = _sign_payload(payload)
    if not hmac.compare_digest(expected_sig, sig):
        raise CsrfError("Invalid CSRF token.")
    return payload


def issue_csrf_token(
    *,
    purpose: str,
    session_id: UUID | None = None,
    now: int | None = None,
) -> str:
    if purpose not in CSRF_PURPOSES:
        raise ValueError("Invalid CSRF purpose.")
    current = int(time.time()) if now is None else int(now)
    ttl = AUTH_SECURITY_SETTINGS.csrf_token_ttl_seconds
    if purpose == CSRF_PURPOSE_PRE_AUTH:
        subject = "anon"
        if session_id is not None:
            raise ValueError("Pre-auth CSRF token must not be bound to a session.")
    else:
        if session_id is None:
            raise ValueError("Authenticated CSRF token requires a session id.")
        subject = str(session_id)

    payload = CsrfTokenPayload(
        nonce=secrets.token_urlsafe(24),
        issued_at=current,
        expires_at=current + ttl,
        purpose=purpose,
        subject=subject,
    )
    return _encode_token(payload)


def _extract_csrf_pair(request: Request) -> tuple[str, str]:
    cookie_token = request.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name)
    header_token = request.headers.get(AUTH_SECURITY_SETTINGS.csrf_header_name)
    if not isinstance(cookie_token, str) or not cookie_token:
        raise CsrfError("Missing CSRF token cookie.")
    if not isinstance(header_token, str) or not header_token:
        raise CsrfError("Missing CSRF token header.")
    if not hmac.compare_digest(cookie_token, header_token):
        raise CsrfError("CSRF token mismatch.")
    return cookie_token, header_token


def validate_csrf(
    request: Request,
    *,
    expected_purpose: str,
    current_session_id: UUID | None = None,
    now: int | None = None,
) -> CsrfTokenPayload:
    if expected_purpose not in CSRF_PURPOSES:
        raise CsrfError("Invalid CSRF validation context.")
    cookie_token, _ = _extract_csrf_pair(request)
    payload = _decode_token(cookie_token)

    current = int(time.time()) if now is None else int(now)
    if payload.expires_at < current:
        raise CsrfError("CSRF token expired.")
    if payload.issued_at > current + 60:
        raise CsrfError("Invalid CSRF token.")
    if payload.purpose != expected_purpose:
        raise CsrfError("CSRF token purpose mismatch.")

    if expected_purpose == CSRF_PURPOSE_PRE_AUTH:
        if payload.subject != "anon":
            raise CsrfError("Invalid CSRF token context.")
    else:
        if current_session_id is None:
            raise CsrfError("Missing authenticated session for CSRF validation.")
        if not hmac.compare_digest(payload.subject, str(current_session_id)):
            raise CsrfError("CSRF token session mismatch.")
    return payload


def validate_origin_and_csrf(
    request: Request,
    *,
    expected_purpose: str,
    current_session_id: UUID | None = None,
    now: int | None = None,
) -> None:
    """Validate Origin first, then CSRF token."""
    validate_origin(request)
    validate_csrf(
        request,
        expected_purpose=expected_purpose,
        current_session_id=current_session_id,
        now=now,
    )


def csrf_cookie_secure(request: Request) -> bool:
    return bool(
        AUTH_SECURITY_SETTINGS.session_cookie_secure_in_https
        and request.url.scheme == "https"
    )


def set_csrf_cookie(response, request: Request, token: str) -> None:
    secure = csrf_cookie_secure(request)
    response.set_cookie(
        key=AUTH_SECURITY_SETTINGS.csrf_cookie_name,
        value=token,
        max_age=AUTH_SECURITY_SETTINGS.csrf_token_ttl_seconds,
        expires=AUTH_SECURITY_SETTINGS.csrf_token_ttl_seconds,
        path=AUTH_SECURITY_SETTINGS.session_cookie_path,
        secure=secure,
        httponly=False,  # double-submit cookie must be readable by frontend JS
        samesite=AUTH_SECURITY_SETTINGS.session_cookie_samesite,
    )


def clear_csrf_cookie(response, request: Request) -> None:
    secure = csrf_cookie_secure(request)
    response.delete_cookie(
        key=AUTH_SECURITY_SETTINGS.csrf_cookie_name,
        path=AUTH_SECURITY_SETTINGS.session_cookie_path,
        secure=secure,
        httponly=False,
        samesite=AUTH_SECURITY_SETTINGS.session_cookie_samesite,
    )

