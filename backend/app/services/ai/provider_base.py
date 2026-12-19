from __future__ import annotations

from typing import Protocol

from .types import AIChatRequest, AIChatResponse


class AIProvider(Protocol):
    provider_name: str

    def chat(self, request: AIChatRequest) -> AIChatResponse:
        """Send a chat request and return a normalized safe response."""
        ...
