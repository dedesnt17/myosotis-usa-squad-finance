from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class AIMessage:
    role: Role
    content: str


@dataclass(frozen=True)
class AIUsage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    # Cost must only be set when pricing source is validated by caller; F1-A does not guess.
    estimated_cost_idr: str | None = None
    pricing_source: str | None = None
    # Provider-reported cost (USD) when available and parseable. Not assumed valid for billing by itself.
    provider_cost_usd: str | None = None
    # True when provider usage contains unsupported/unknown cost-bearing fields (cache/web search/surcharge/etc).
    has_unknown_cost_components: bool = False


@dataclass(frozen=True)
class AIChatRequest:
    model: str
    messages: list[AIMessage]
    temperature: float = 0.2
    max_tokens: int | None = None
    user: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AIChatResponse:
    provider: str
    model: str
    output_text: str
    finish_reason: str | None = None
    usage: AIUsage = field(default_factory=AIUsage)
    raw_id: str | None = None
    # Safe metadata only (no secrets, no raw headers).
    metadata: dict[str, Any] = field(default_factory=dict)
