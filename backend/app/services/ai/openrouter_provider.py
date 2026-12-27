from __future__ import annotations

import json
from decimal import Decimal
from typing import Any, Mapping

import httpx

from app.core.config import Settings

from .errors import (
    AIConfigError,
    AIProviderAuthError,
    AIProviderBadResponseError,
    AIProviderRateLimitError,
    AIProviderRequestError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)
from .types import AIChatRequest, AIChatResponse, AIUsage

_REDACT_KEYS = ("authorization", "api_key", "openrouter_api_key", "bearer")


def _redact_text(value: str) -> str:
    # Defensive: never return secrets in error strings.
    redacted = value
    for marker in _REDACT_KEYS:
        if marker.lower() in redacted.lower():
            # Keep message generic when sensitive marker appears.
            return "provider error (details redacted)"
    # Avoid echoing very long/structured upstream bodies.
    if len(redacted) > 300:
        return redacted[:300] + "..."
    return redacted


class OpenRouterProvider:
    provider_name = "openrouter"

    def __init__(
        self,
        *,
        settings: Settings,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._settings = settings
        self._client = client
        self._transport = transport

    def _headers(self) -> dict[str, str]:
        key = self._settings.get_openrouter_api_key()
        if not key:
            raise AIConfigError(
                safe_message="OpenRouter API key is not configured.",
                code="ai_not_configured",
            )
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        # Optional OpenRouter attribution headers; safe non-secret values only.
        if self._settings.openrouter_site_url.strip():
            headers["HTTP-Referer"] = self._settings.openrouter_site_url.strip()
        if self._settings.openrouter_app_name.strip():
            headers["X-Title"] = self._settings.openrouter_app_name.strip()
        return headers

    def _endpoint(self) -> str:
        base = self._settings.openrouter_base_url_normalized()
        if not base:
            raise AIConfigError(safe_message="OpenRouter base URL is not configured.", code="ai_not_configured")
        return f"{base}/chat/completions"

    def _build_payload(self, request: AIChatRequest) -> dict[str, Any]:
        model = (request.model or "").strip()
        if not model:
            raise AIConfigError(
                safe_message="OpenRouter model is not configured.",
                code="ai_model_not_configured",
            )
        if not request.messages:
            raise AIProviderRequestError(
                safe_message="AI request must include at least one message.",
                code="ai_bad_request",
            )

        messages: list[dict[str, str]] = []
        for m in request.messages:
            role = str(m.role).strip()
            content = m.content if isinstance(m.content, str) else ""
            if role not in {"system", "user", "assistant"}:
                raise AIProviderRequestError(
                    safe_message="AI message role is invalid.",
                    code="ai_bad_request",
                )
            if not content.strip():
                raise AIProviderRequestError(
                    safe_message="AI message content must not be empty.",
                    code="ai_bad_request",
                )
            messages.append({"role": role, "content": content})

        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": request.temperature,
        }
        if request.max_tokens is not None:
            payload["max_tokens"] = request.max_tokens
        if request.user:
            # caller must pass non-sensitive stable identifier only
            payload["user"] = request.user
        return payload

    def _request(self, payload: dict[str, Any]) -> httpx.Response:
        timeout = httpx.Timeout(self._settings.openrouter_timeout_seconds)

        def send(client: httpx.Client) -> httpx.Response:
            return client.post(self._endpoint(), headers=self._headers(), json=payload)

        # Maksimal satu HTTP request per logical AI request.
        # Timeout/transport errors and HTTP 5xx gateway responses are ambiguous:
        # upstream may already have processed a paid request, so no automatic retry.
        try:
            if self._client is not None:
                return send(self._client)
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                return send(client)
        except httpx.TimeoutException as exc:
            # Ambiguous: request may have been processed. Do not auto-retry.
            raise AIProviderTimeoutError(
                safe_message="AI provider request timed out. Please try again after checking status.",
                code="ai_timeout",
                retryable=False,
                ambiguous=True,
            ) from exc
        except httpx.RequestError as exc:
            # Ambiguous: could have been sent before/around failure. Do not auto-retry.
            raise AIProviderUnavailableError(
                safe_message="AI provider request failed before a confirmed response. Cost/status is ambiguous; no automatic retry was attempted.",
                code="ai_unavailable_ambiguous",
                retryable=False,
                ambiguous=True,
            ) from exc

    def _map_http_error(self, response: httpx.Response) -> None:
        status = response.status_code
        if status in {401, 403}:
            raise AIProviderAuthError(
                safe_message="AI provider authentication failed.",
                code="ai_provider_auth",
                status_code=status,
            )
        if status == 429:
            raise AIProviderRateLimitError(
                safe_message="AI provider rate limit reached. Please try again later.",
                code="ai_provider_rate_limited",
                status_code=status,
                retryable=True,
            )
        if 400 <= status < 500:
            raise AIProviderRequestError(
                safe_message="AI provider rejected the request.",
                code="ai_provider_bad_request",
                status_code=status,
            )
        if 500 <= status < 600:
            # 5xx is ambiguous: request may have been processed upstream before gateway error.
            raise AIProviderUnavailableError(
                safe_message="AI provider returned a server/gateway error. Request outcome is ambiguous; no automatic retry was attempted.",
                code="ai_provider_5xx_ambiguous",
                status_code=status,
                retryable=False,
                ambiguous=True,
            )
        raise AIProviderUnavailableError(
            safe_message="AI provider returned an unexpected response.",
            code="ai_provider_error",
            status_code=status,
        )

    def _parse_response(self, response: httpx.Response, *, requested_model: str) -> AIChatResponse:
        try:
            data = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            # Response was received (possibly HTTP 200). Outcome/cost is ambiguous.
            raise AIProviderBadResponseError(
                safe_message="AI provider returned an invalid response after receiving the request. Outcome is ambiguous.",
                code="ai_bad_response",
                status_code=response.status_code,
                retryable=False,
                ambiguous=True,
            ) from exc

        if not isinstance(data, Mapping):
            raise AIProviderBadResponseError(
                safe_message="AI provider returned an invalid response after receiving the request. Outcome is ambiguous.",
                code="ai_bad_response",
                status_code=response.status_code,
                retryable=False,
                ambiguous=True,
            )

        # OpenRouter/OpenAI-compatible shape
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices:
            raise AIProviderBadResponseError(
                safe_message="AI provider returned no choices after receiving the request. Outcome is ambiguous.",
                code="ai_bad_response",
                status_code=response.status_code,
                retryable=False,
                ambiguous=True,
            )
        first = choices[0]
        if not isinstance(first, Mapping):
            raise AIProviderBadResponseError(
                safe_message="AI provider returned an invalid response after receiving the request. Outcome is ambiguous.",
                code="ai_bad_response",
                status_code=response.status_code,
                retryable=False,
                ambiguous=True,
            )
        message = first.get("message")
        if not isinstance(message, Mapping):
            raise AIProviderBadResponseError(
                safe_message="AI provider returned an invalid response after receiving the request. Outcome is ambiguous.",
                code="ai_bad_response",
                status_code=response.status_code,
                retryable=False,
                ambiguous=True,
            )
        content = message.get("content")
        if isinstance(content, str):
            output_text = content
        elif isinstance(content, list):
            # Some providers return structured content parts; accept text parts only.
            parts: list[str] = []
            for part in content:
                if isinstance(part, Mapping) and part.get("type") == "text" and isinstance(part.get("text"), str):
                    parts.append(part["text"])
            output_text = "".join(parts)
        else:
            output_text = ""

        if not output_text.strip():
            raise AIProviderBadResponseError(
                safe_message="AI provider returned an empty response after receiving the request. Outcome is ambiguous.",
                code="ai_bad_response",
                status_code=response.status_code,
                retryable=False,
                ambiguous=True,
            )

        usage_raw = data.get("usage")
        usage = AIUsage()
        if isinstance(usage_raw, Mapping):
            def _int_or_none(v: Any) -> int | None:
                return v if isinstance(v, int) and v >= 0 else None

            in_t = _int_or_none(usage_raw.get("prompt_tokens"))
            out_t = _int_or_none(usage_raw.get("completion_tokens"))
            total_t = _int_or_none(usage_raw.get("total_tokens"))
            if total_t is None and in_t is not None and out_t is not None:
                total_t = in_t + out_t

            # Provider-reported cost (USD) may be present (e.g. OpenRouter "cost").
            provider_cost_usd: str | None = None
            raw_cost = usage_raw.get("cost")
            if isinstance(raw_cost, (int, float, str)) and not isinstance(raw_cost, bool):
                try:
                    d = Decimal(str(raw_cost))
                    if d >= 0:
                        provider_cost_usd = str(d)
                except Exception:
                    provider_cost_usd = None

            # Fail closed on unknown cost-bearing components we do not model.
            # Any usage detail beyond basic token counts may indicate cache/tool/web-search/surcharge pricing.
            known_keys = {"prompt_tokens", "completion_tokens", "total_tokens", "cost"}
            unknown_keys = {str(k) for k in usage_raw.keys() if str(k) not in known_keys}
            has_unknown = False
            # If provider reports only cost + basic tokens, we can still use max(provider_cost, estimate) later.
            # But detailed breakdown fields are treated as unsupported unless proven empty/zero-safe.
            for k in unknown_keys:
                v = usage_raw.get(k)
                if isinstance(v, Mapping):
                    # e.g. prompt_tokens_details.cached_tokens / audio_tokens, completion_tokens_details.reasoning_tokens
                    # Any positive/non-zero numeric detail is unsupported.
                    for vv in v.values():
                        if isinstance(vv, (int, float)) and not isinstance(vv, bool) and float(vv) != 0:
                            has_unknown = True
                            break
                        if isinstance(vv, str) and vv.strip() not in ("", "0", "0.0"):
                            # unknown string detail
                            has_unknown = True
                            break
                    if has_unknown:
                        break
                    # Non-empty detail map with unknown semantics: fail closed.
                    if len(v.keys()) > 0:
                        has_unknown = True
                        break
                elif isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) != 0:
                    has_unknown = True
                    break
                elif isinstance(v, str) and v.strip() not in ("", "0", "0.0"):
                    has_unknown = True
                    break
                elif v not in (None, {}, [], 0, 0.0):
                    # unknown structure
                    has_unknown = True
                    break

            usage = AIUsage(
                input_tokens=in_t,
                output_tokens=out_t,
                total_tokens=total_t,
                provider_cost_usd=provider_cost_usd,
                has_unknown_cost_components=has_unknown,
            )

        model = data.get("model") if isinstance(data.get("model"), str) else requested_model
        finish_reason = first.get("finish_reason") if isinstance(first.get("finish_reason"), str) else None
        raw_id = data.get("id") if isinstance(data.get("id"), str) else None

        # Never include raw headers/body/provider key.
        meta = {
            "status_code": response.status_code,
        }
        return AIChatResponse(
            provider=self.provider_name,
            model=model,
            output_text=output_text,
            finish_reason=finish_reason,
            usage=usage,
            raw_id=raw_id,
            metadata=meta,
        )

    def chat(self, request: AIChatRequest) -> AIChatResponse:
        payload = self._build_payload(request)
        requested_model = str(payload["model"])
        try:
            response = self._request(payload)
        except (AIConfigError, AIProviderTimeoutError, AIProviderUnavailableError, AIProviderRequestError):
            raise
        except Exception as exc:
            # Last-resort safety net: do not leak unexpected details.
            raise AIProviderUnavailableError(
                safe_message="AI provider request failed.",
                code="ai_provider_error",
                retryable=False,
            ) from exc

        if response.status_code >= 400:
            # Do not parse/log raw error body (may contain sensitive echo).
            self._map_http_error(response)

        return self._parse_response(response, requested_model=requested_model)
