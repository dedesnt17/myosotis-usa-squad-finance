"""Security primitives: password hashing, session tokens, and redaction.

Phase A (Auth & RBAC V1):
- Argon2id password hashing/verification via argon2-cffi.
- Cryptographically secure session token generation (>= 256-bit entropy).
- SHA-256 session token hashing for DB storage (raw token never stored).
- Sensitive-data redaction helpers for logs/audit payloads.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHash, VerificationError, VerifyMismatchError

logger = logging.getLogger(__name__)

# Argon2id parameters (explicit; tuned for server-side auth without being excessive).
_PASSWORD_HASHER = PasswordHasher(
    type=Type.ID,
    time_cost=3,
    memory_cost=65536,  # KiB (64 MiB)
    parallelism=2,
    hash_len=32,
    salt_len=16,
)

MIN_SESSION_TOKEN_BYTES = 32  # 256-bit entropy minimum
_SHA256_HEX_RE = re.compile(r"^[a-f0-9]{64}$")

# Keys treated as sensitive anywhere in audit/log payloads (case-insensitive).
SENSITIVE_KEY_FRAGMENTS = (
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
    "private_key",
    "access_key",
    "refresh_token",
    "session_token",
    "db_password",
)

REDACTED_VALUE = "[REDACTED]"


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id.

    The plaintext password is never logged or returned.
    """
    if not isinstance(plain_password, str) or not plain_password:
        raise ValueError("Password must be a non-empty string.")
    return _PASSWORD_HASHER.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash.

    Returns False for invalid/mismatched credentials without leaking details.
    """
    if not isinstance(plain_password, str) or not plain_password:
        return False
    if not isinstance(password_hash, str) or not password_hash:
        return False
    try:
        _PASSWORD_HASHER.verify(password_hash, plain_password)
        return True
    except (VerifyMismatchError, InvalidHash, VerificationError):
        return False
    except Exception:
        # Never leak verification internals; treat as auth failure.
        logger.warning("Password verification failed due to unexpected error.")
        return False


def password_needs_rehash(password_hash: str) -> bool:
    """Return True when an existing hash should be upgraded to current parameters."""
    if not isinstance(password_hash, str) or not password_hash:
        return True
    try:
        return _PASSWORD_HASHER.check_needs_rehash(password_hash)
    except Exception:
        return True


def generate_session_token(*, nbytes: int = MIN_SESSION_TOKEN_BYTES) -> str:
    """Generate a cryptographically secure session token.

    Uses secrets.token_urlsafe with >= 256-bit entropy by default.
    The raw token must only be returned to the caller for cookie setting;
    it must never be stored in DB or logs.
    """
    if not isinstance(nbytes, int) or nbytes < MIN_SESSION_TOKEN_BYTES:
        raise ValueError(
            f"Session token must be at least {MIN_SESSION_TOKEN_BYTES} bytes (256-bit entropy)."
        )
    return secrets.token_urlsafe(nbytes)


def hash_session_token(token: str) -> str:
    """Hash a raw session token with SHA-256 for database storage/lookup."""
    if not isinstance(token, str) or not token.strip():
        raise ValueError("Session token must be a non-empty string.")
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def verify_session_token_hash(token: str, expected_hash: str) -> bool:
    """Constant-time comparison for a raw session token against stored SHA-256 hash."""
    if not isinstance(token, str) or not token.strip():
        return False
    if not isinstance(expected_hash, str) or _SHA256_HEX_RE.fullmatch(expected_hash) is None:
        return False
    actual = hash_session_token(token)
    return hmac.compare_digest(actual, expected_hash)


def _is_sensitive_key(key: str) -> bool:
    lowered = key.lower()
    return any(fragment in lowered for fragment in SENSITIVE_KEY_FRAGMENTS)


def _json_sort_key(value: Any) -> str:
    """Return a deterministic sort key for normalized JSON-safe values."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def normalize_audit_payload(value: Any) -> Any:
    """Normalize a value into a PostgreSQL JSONB-compatible structure.

    Supported normalizations:
    - datetime -> ISO 8601 string
    - UUID -> string
    - Decimal -> string (precision preserved)
    - Enum -> normalized enum value
    - tuple/set -> list (set sorted deterministically)
    - Mapping/list -> recursively normalized

    Unsupported custom objects are rejected explicitly.
    """
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        # JSON allows float; reject NaN/Infinity which PostgreSQL JSONB rejects.
        if value != value or value in (float("inf"), float("-inf")):
            raise TypeError("Unsupported audit payload float value: non-finite")
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Enum):
        return normalize_audit_payload(value.value)
    if isinstance(value, Mapping):
        normalized: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(
                    f"Unsupported audit payload mapping key type: {type(key).__name__}"
                )
            normalized[key] = normalize_audit_payload(item)
        return normalized
    if isinstance(value, (list, tuple)):
        return [normalize_audit_payload(item) for item in value]
    if isinstance(value, set):
        normalized_items = [normalize_audit_payload(item) for item in value]
        normalized_items.sort(key=_json_sort_key)
        return normalized_items
    raise TypeError(f"Unsupported audit payload type: {type(value).__name__}")


def redact_sensitive_data(value: Any) -> Any:
    """Redact secrets/credentials and normalize payload for safe JSONB audit/log use.

    Returns a redacted, JSONB-compatible copy; the original value is not mutated.
    Sensitive keys are redacted before nested values are stored.
    """
    if isinstance(value, Mapping):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise TypeError(
                    f"Unsupported audit payload mapping key type: {type(key).__name__}"
                )
            if _is_sensitive_key(key):
                redacted[key] = REDACTED_VALUE
            else:
                redacted[key] = redact_sensitive_data(item)
        return redacted
    if isinstance(value, (list, tuple)):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, set):
        redacted_items = [redact_sensitive_data(item) for item in value]
        redacted_items.sort(key=_json_sort_key)
        return redacted_items
    # Scalar / supported normalizable value (or unsupported -> explicit TypeError).
    return normalize_audit_payload(value)
