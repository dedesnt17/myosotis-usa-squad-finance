"""Security-related application settings for Auth & RBAC V1.

These are code-level defaults approved by Owner. Values that may vary by
environment can later be promoted to .env, but secrets must never be committed.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AuthSecuritySettings:
    session_cookie_name: str = "myosotis_session"
    session_absolute_ttl_hours: int = 12
    session_token_bytes: int = 32  # 256-bit entropy
    session_last_seen_update_seconds: int = 300  # throttle DB writes
    session_cookie_path: str = "/"
    session_cookie_samesite: str = "lax"
    session_cookie_secure_in_https: bool = True

    # Login abuse protection (Phase B+ enforcement; constants defined in Phase A)
    login_rate_limit_window_seconds: int = 60
    login_rate_limit_max_attempts: int = 5

    # CSRF (Phase B security patch enforcement)
    csrf_cookie_name: str = "myosotis_csrf"
    csrf_header_name: str = "X-CSRF-Token"
    csrf_token_ttl_seconds: int = 12 * 3600


AUTH_SECURITY_SETTINGS = AuthSecuritySettings()
