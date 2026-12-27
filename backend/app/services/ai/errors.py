from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AISafeError(Exception):
    """Base error with a safe, user/loggable message (no secrets)."""

    safe_message: str
    code: str
    status_code: int | None = None
    retryable: bool = False
    # True when provider outcome is ambiguous (request may have been processed/cost incurred).
    ambiguous: bool = False

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.safe_message


class AIConfigError(AISafeError):
    pass


class AIProviderAuthError(AISafeError):
    pass


class AIProviderRateLimitError(AISafeError):
    pass


class AIProviderTimeoutError(AISafeError):
    pass


class AIProviderUnavailableError(AISafeError):
    pass


class AIProviderBadResponseError(AISafeError):
    pass


class AIProviderRequestError(AISafeError):
    pass
