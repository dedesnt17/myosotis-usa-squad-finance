from __future__ import annotations

import httpx
import pytest

from app.core.config import Settings
from app.services.ai.errors import (
    AIConfigError,
    AIProviderAuthError,
    AIProviderBadResponseError,
    AIProviderRequestError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)
from app.services.ai.openrouter_provider import OpenRouterProvider
from app.services.ai.types import AIChatRequest, AIMessage


def _settings(**overrides) -> Settings:
    base = dict(
        openrouter_api_key="test-openrouter-key",  # test-only value; never real
        openrouter_base_url="https://openrouter.ai/api/v1",
        openrouter_model="openai/gpt-4o-mini",
        openrouter_timeout_seconds=5,
        openrouter_max_retries=0,
        openrouter_app_name="Myosotis x USA Squad",
        openrouter_site_url="http://localhost:3000",
    )
    base.update(overrides)
    return Settings(**base)


def _request(model: str = "openai/gpt-4o-mini") -> AIChatRequest:
    return AIChatRequest(
        model=model,
        messages=[
            AIMessage(role="system", content="You are a helpful assistant."),
            AIMessage(role="user", content="Halo"),
        ],
        temperature=0.2,
    )


def test_openrouter_success_maps_response_and_usage():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url == httpx.URL("https://openrouter.ai/api/v1/chat/completions")
        assert request.headers["Authorization"] == "Bearer test-openrouter-key"
        assert request.headers["Content-Type"] == "application/json"
        assert "X-Title" in request.headers
        body = request.read().decode("utf-8")
        assert "test-openrouter-key" not in body or "Bearer" not in body  # body has no auth header
        payload = __import__("json").loads(body)
        assert payload["model"] == "openai/gpt-4o-mini"
        assert payload["messages"][1]["content"] == "Halo"
        return httpx.Response(
            200,
            json={
                "id": "gen-123",
                "model": "openai/gpt-4o-mini",
                "choices": [
                    {"message": {"role": "assistant", "content": "Halo juga!"}, "finish_reason": "stop"}
                ],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    provider = OpenRouterProvider(settings=_settings(), transport=httpx.MockTransport(handler))
    res = provider.chat(_request())

    assert res.provider == "openrouter"
    assert res.model == "openai/gpt-4o-mini"
    assert res.output_text == "Halo juga!"
    assert res.finish_reason == "stop"
    assert res.raw_id == "gen-123"
    assert res.usage.input_tokens == 10
    assert res.usage.output_tokens == 5
    assert res.usage.total_tokens == 15
    assert res.usage.estimated_cost_idr is None  # no pricing guess
    assert res.metadata["status_code"] == 200


def test_openrouter_invalid_api_key_maps_to_safe_auth_error():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "Invalid API key"}})

    provider = OpenRouterProvider(settings=_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderAuthError) as exc:
        provider.chat(_request())

    assert exc.value.code == "ai_provider_auth"
    assert "Invalid API key" not in str(exc.value)
    assert "test-openrouter-key" not in str(exc.value)


def test_openrouter_timeout_is_not_retried_automatically():
    calls = {"count": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        raise httpx.ReadTimeout("timed out", request=None)

    provider = OpenRouterProvider(
        settings=_settings(openrouter_max_retries=2),
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(AIProviderTimeoutError) as exc:
        provider.chat(_request())

    assert calls["count"] == 1  # no blind retry on ambiguous timeout
    assert exc.value.retryable is False
    assert "timed out" not in str(exc.value).lower() or str(exc.value) == "AI provider request timed out. Please try again after checking status."


def test_openrouter_unavailable_status_maps_safely():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503, json={"error": "upstream down"})

    provider = OpenRouterProvider(settings=_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderUnavailableError) as exc:
        provider.chat(_request())

    assert exc.value.status_code == 503
    assert "upstream down" not in str(exc.value)


def test_openrouter_malformed_json_maps_to_bad_response():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"not-json")

    provider = OpenRouterProvider(settings=_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderBadResponseError) as exc:
        provider.chat(_request())

    assert exc.value.code == "ai_bad_response"


def test_openrouter_missing_choices_maps_to_bad_response():
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"id": "x", "model": "m", "choices": []})

    provider = OpenRouterProvider(settings=_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderBadResponseError):
        provider.chat(_request())


def test_openrouter_missing_api_key_fails_safely():
    provider = OpenRouterProvider(settings=_settings(openrouter_api_key=""), transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    with pytest.raises(AIConfigError) as exc:
        provider.chat(_request())

    assert exc.value.code == "ai_not_configured"
    assert "key" in str(exc.value).lower()


def test_openrouter_missing_model_fails_safely():
    def handler(_: httpx.Request) -> httpx.Response:
        raise AssertionError("provider should not be called when model missing")

    provider = OpenRouterProvider(settings=_settings(openrouter_model=""), transport=httpx.MockTransport(handler))
    with pytest.raises(AIConfigError) as exc:
        provider.chat(AIChatRequest(model="", messages=[AIMessage(role="user", content="hi")]))

    assert exc.value.code == "ai_model_not_configured"


def test_openrouter_rejects_empty_message_content_without_calling_provider():
    def handler(_: httpx.Request) -> httpx.Response:
        raise AssertionError("provider should not be called for invalid request")

    provider = OpenRouterProvider(settings=_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderRequestError):
        provider.chat(AIChatRequest(model="openai/gpt-4o-mini", messages=[AIMessage(role="user", content="   ")]))


def test_openrouter_does_not_retry_non_transient_4xx():
    calls = {"count": 0}

    def handler(_: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        return httpx.Response(400, json={"error": "bad"})

    provider = OpenRouterProvider(settings=_settings(openrouter_max_retries=2), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderRequestError):
        provider.chat(_request())

    assert calls["count"] == 1
