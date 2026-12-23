"""Unit tests for AI runtime multi-agent OpenRouter prep (no DB, no paid requests)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import math
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.ai_budget_policy import AI_BUDGET_POLICY
from app.core.agent_permissions import AgentAction, AgentDataScope
from app.services.ai.types import AIChatRequest, AIChatResponse, AIUsage
from app.services.ai_runtime_service import (
    AIRuntimeError,
    BudgetSnapshot,
    _budget_warnings,
    _estimate_max_request_cost_idr,
    _estimate_text_tokens,
    _pricing_state_for_model,
    _resolve_model_for_agent,
    send_message,
)
from app.services.ai.types import AIMessage as ProviderMessage


class FakeProvider:
    def __init__(self, response: AIChatResponse | None = None, exc: Exception | None = None):
        self.response = response
        self.exc = exc
        self.calls: list[AIChatRequest] = []

    def chat(self, request: AIChatRequest) -> AIChatResponse:
        self.calls.append(request)
        if self.exc:
            raise self.exc
        assert self.response is not None
        return self.response


class FakeScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalar_one(self):
        return self._value

    def scalars(self):
        return self

    def all(self):
        if isinstance(self._value, list):
            return self._value
        return []


class FakeDB:
    def __init__(self):
        self.added = []
        self.commits = 0
        self.rollbacks = 0
        self.flushed = 0
        self.execute_calls = []

    def execute(self, stmt, params=None):
        self.execute_calls.append((stmt, params))
        # default: no rows / scalar 0
        return FakeScalarResult(0)

    def add(self, obj):
        self.added.append(obj)

    def add_all(self, objs):
        self.added.extend(list(objs))

    def flush(self):
        self.flushed += 1

    def commit(self):
        self.commits += 1

    def refresh(self, obj):
        return None

    def rollback(self):
        self.rollbacks += 1


def _settings(**overrides):
    base = dict(
        openrouter_model_char="openai/gpt-6-luna",
        openrouter_model_ran="anthropic/claude-haiku-5.5",
        openrouter_model_racha="openai/gpt-6-luna",
        openrouter_pricing_validated=True,
        openrouter_pricing_source="owner_validated_test",
        openrouter_pricing_validated_at="2026-12-22T00:00:00Z",
        openrouter_model_pricing_json='{"openai/gpt-6-luna":{"input_usd_per_1m":0.10,"output_usd_per_1m":0.50},"anthropic/claude-haiku-5.5":{"input_usd_per_1m":0.10,"output_usd_per_1m":0.50}}',
        openrouter_fx_usd_idr=16000,
        openrouter_fx_source="owner_validated_fx",
        openrouter_fx_validated_at="2026-12-22T00:00:00Z",
        openrouter_pricing_safety_buffer_pct=0.20,
        openrouter_max_estimated_output_tokens=256,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _actor():
    return SimpleNamespace(id=uuid4(), role="owner", is_active=True, username="owner")


def _conversation(agent_key="char"):
    return SimpleNamespace(id=uuid4(), user_id=None, agent_key=agent_key, title=None, status="active")


def _patch_common(monkeypatch, *, settings, spent=Decimal("0"), pricing_validated=True, pricing_source="owner_validated_test"):
    import app.services.ai_runtime_service as rt

    monkeypatch.setattr(rt, "get_settings", lambda: settings)
    monkeypatch.setattr(rt, "_require_ai_access", lambda actor: None)
    monkeypatch.setattr(rt, "_get_or_create_default_agent", lambda db, agent_key: SimpleNamespace(key=agent_key, is_active=True))
    monkeypatch.setattr(rt, "_ensure_agent_permissions", lambda db, agent_key: None)
    monkeypatch.setattr(rt, "_load_history", lambda db, conversation_id, limit=40: [])
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: (_ for _ in ()).throw(AssertionError("conversation patch missing")))

    def fake_snapshot(db, *, pricing_validated, pricing_source):
        spent_dec = Decimal(str(spent))
        hard_cap = Decimal(AI_BUDGET_POLICY.internal_hard_cap_idr)
        remaining = hard_cap - spent_dec
        if remaining < 0:
            remaining = Decimal("0")
        return BudgetSnapshot(
            monthly_budget_idr=AI_BUDGET_POLICY.monthly_budget_idr,
            hard_cap_idr=AI_BUDGET_POLICY.internal_hard_cap_idr,
            reserve_idr=AI_BUDGET_POLICY.reserve_idr,
            warning_1_idr=AI_BUDGET_POLICY.warning_1_idr,
            warning_2_idr=AI_BUDGET_POLICY.warning_2_idr,
            spent_idr=spent_dec,
            remaining_to_hard_cap_idr=remaining,
            pricing_validated=pricing_validated,
            pricing_source=pricing_source,
        )

    monkeypatch.setattr(rt, "_budget_snapshot", fake_snapshot)
    monkeypatch.setattr(rt, "_acquire_budget_lock_conn", lambda: object())
    monkeypatch.setattr(rt, "_release_budget_lock_conn", lambda conn: None)
    monkeypatch.setattr(rt, "record_audit_event", lambda *args, **kwargs: None)
    return rt


def test_resolve_model_per_agent() -> None:
    s = _settings()
    assert _resolve_model_for_agent("char", s) == "openai/gpt-6-luna"
    assert _resolve_model_for_agent("ran", s) == "anthropic/claude-haiku-5.5"
    assert _resolve_model_for_agent("racha", s) == "openai/gpt-6-luna"


def test_resolve_model_missing_fails_closed() -> None:
    s = _settings(openrouter_model_char="")
    with pytest.raises(AIRuntimeError) as e:
        _resolve_model_for_agent("char", s)
    assert e.value.code == "ai_model_not_configured"


def test_pricing_not_validated_blocks() -> None:
    s = _settings(openrouter_pricing_validated=False)
    ok, source, inp, out, reason = _pricing_state_for_model("openai/gpt-6-luna", s)
    assert ok is False
    assert inp is None and out is None
    assert reason == "pricing_not_validated"


def test_fx_missing_blocks() -> None:
    s = _settings(openrouter_fx_usd_idr=None)
    ok, *_rest, reason = _pricing_state_for_model("openai/gpt-6-luna", s)
    assert ok is False
    assert reason == "fx_not_validated"


def test_model_pricing_missing_blocks() -> None:
    s = _settings(openrouter_model_pricing_json='{"other/model":{"input_usd_per_1m":0.1,"output_usd_per_1m":0.5}}')
    ok, *_rest, reason = _pricing_state_for_model("openai/gpt-6-luna", s)
    assert ok is False
    assert reason == "model_pricing_missing"


def test_safety_buffer_applied() -> None:
    s = _settings(openrouter_fx_usd_idr=16000, openrouter_pricing_safety_buffer_pct=0.20)
    ok, source, inp, out, reason = _pricing_state_for_model("openai/gpt-6-luna", s)
    assert ok is True
    assert reason is None
    # 0.10 USD/1M * 16000 * 1.2 = 1920 IDR/1M
    assert inp == Decimal("1920.000")
    # 0.50 USD/1M * 16000 * 1.2 = 9600 IDR/1M
    assert out == Decimal("9600.000")


def test_max_estimated_cost_is_conservative() -> None:
    msgs = [ProviderMessage(role="system", content="s" * 300), ProviderMessage(role="user", content="u" * 300)]
    cost = _estimate_max_request_cost_idr(messages=msgs, max_output_tokens=100, input_idr_per_1m=Decimal("1920"), output_idr_per_1m=Decimal("9600"))
    assert cost > Decimal("0")
    # manual rough lower bound: (200 input tokens * 1920 + 100 output * 9600)/1_000_000 = (384000 + 960000)/1_000_000 = 1.344
    assert cost >= Decimal("1.34")


def test_send_message_blocks_when_pricing_not_validated_provider_not_called(monkeypatch) -> None:
    s = _settings(openrouter_pricing_validated=False)
    _patch_common(monkeypatch, settings=s)
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor()
    conv = _conversation("char")
    conv.user_id = actor.id
    monkeypatch.setattr("app.services.ai_runtime_service._conversation_for_user", lambda db, conversation_id, user: conv)

    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_pricing_not_validated"
    assert provider.calls == []


def test_send_message_blocks_when_fx_missing_provider_not_called(monkeypatch) -> None:
    s = _settings(openrouter_fx_usd_idr=None)
    _patch_common(monkeypatch, settings=s)
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr("app.services.ai_runtime_service._conversation_for_user", lambda db, conversation_id, user: conv)

    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_pricing_not_validated"
    assert provider.calls == []


def test_max_estimated_cost_blocks_before_provider(monkeypatch) -> None:
    # Very expensive pricing to force preflight block.
    s = _settings(openrouter_model_pricing_json='{"openai/gpt-6-luna":{"input_usd_per_1m":100,"output_usd_per_1m":100}}', openrouter_fx_usd_idr=16000, openrouter_pricing_safety_buffer_pct=0.20, openrouter_max_estimated_output_tokens=1000)
    _patch_common(monkeypatch, settings=s, spent=Decimal("79999.00"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr("app.services.ai_runtime_service._conversation_for_user", lambda db, conversation_id, user: conv)

    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_budget_hard_cap"
    assert provider.calls == []


def test_hard_stop_blocks_at_cap_provider_not_called(monkeypatch) -> None:
    s = _settings()
    _patch_common(monkeypatch, settings=s, spent=Decimal("80000.00"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("racha"); conv.user_id = actor.id
    monkeypatch.setattr("app.services.ai_runtime_service._conversation_for_user", lambda db, conversation_id, user: conv)

    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_budget_hard_cap"
    assert provider.calls == []


def test_success_uses_agent_model_and_records_usage(monkeypatch) -> None:
    s = _settings()
    _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="anthropic/claude-haiku-5.5", output_text="ok", usage=AIUsage(10,20,30)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("ran"); conv.user_id = actor.id
    monkeypatch.setattr("app.services.ai_runtime_service._conversation_for_user", lambda db, conversation_id, user: conv)

    result = send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert len(provider.calls) == 1
    assert provider.calls[0].model == "anthropic/claude-haiku-5.5"
    # usage recorded (AIUsageEvent added to db)
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    unique = list({id(o): o for o in usage_events}.values())
    assert len(unique) == 1
    ev = unique[0]
    assert ev.agent_key == "ran"
    assert ev.model == "anthropic/claude-haiku-5.5"
    assert ev.request_status == "success"
    assert ev.estimated_cost_idr is not None


def test_model_mismatch_blocks(monkeypatch) -> None:
    s = _settings()
    _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    # provider returns different model than requested/priced
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="some/other-model", output_text="ok", usage=AIUsage(10,20,30)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr("app.services.ai_runtime_service._conversation_for_user", lambda db, conversation_id, user: conv)

    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_cost_reconciliation_required"
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    assert any(ev.request_status == "timeout" and ev.estimated_cost_idr is not None for ev in usage_events)


def test_budget_warnings_still_apply() -> None:
    snap50 = BudgetSnapshot(100000,80000,20000,50000,70000,Decimal("50000"),Decimal("30000"),True,"s")
    snap70 = BudgetSnapshot(100000,80000,20000,50000,70000,Decimal("70000"),Decimal("10000"),True,"s")
    assert _budget_warnings(snap50) == ["warning_50000"]
    assert _budget_warnings(snap70) == ["warning_70000"]
from app.services.ai_runtime_service import _ensure_agent_permissions
from app.services.authorization_service import AuthorizationError


def test_permissions_mapping_unchanged(monkeypatch) -> None:
    import app.services.ai_runtime_service as rt
    calls = []
    monkeypatch.setattr(rt, "authorize_agent_action", lambda db, agent_key, action, resource=None: calls.append(("action", agent_key, action, resource)))
    monkeypatch.setattr(rt, "authorize_agent_scope", lambda db, agent_key, scope: calls.append(("scope", agent_key, scope)))

    _ensure_agent_permissions(None, agent_key="ran")
    _ensure_agent_permissions(None, agent_key="char")
    _ensure_agent_permissions(None, agent_key="racha")

    assert ("action", "ran", AgentAction.CONTENT_DRAFT_CREATE, "content_draft") in calls
    assert ("scope", "ran", AgentDataScope.CONTENT_DRAFTS) in calls
    assert ("action", "char", AgentAction.FINANCE_DRAFT_CREATE, "transaction_draft") in calls
    assert ("scope", "char", AgentDataScope.TRANSACTIONS) in calls
    assert ("action", "racha", AgentAction.FINANCE_READ, "financial_summary") in calls
    assert ("scope", "racha", AgentDataScope.FINANCIAL_SUMMARIES) in calls

    with pytest.raises(AuthorizationError):
        _ensure_agent_permissions(None, agent_key="unknown")


def test_send_message_uses_backend_agent_model_not_frontend(monkeypatch) -> None:
    # Ran must use haiku model even though char uses luna.
    s = _settings()
    _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    import app.services.ai_runtime_service as rt
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    result = send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert provider.calls[0].model == "openai/gpt-6-luna"

def test_rounding_round_up() -> None:
    from app.services.ai_runtime_service import _estimate_max_request_cost_idr as est
    # Force tiny numbers: 1 msg => estimator adds overhead, but result must be quantized to 0.01 step ROUND_UP.
    msgs = [ProviderMessage(role="user", content="a")]
    cost = est(messages=msgs, max_output_tokens=1, input_idr_per_1m=Decimal("1"), output_idr_per_1m=Decimal("1"))
    # 0.000xxx should round UP to 0.01
    assert cost == Decimal("0.01")


def test_provider_cost_higher_than_token_estimate_used(monkeypatch) -> None:
    s = _settings()
    _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    # token cost tiny, provider reports higher USD cost
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(input_tokens=1, output_tokens=1, total_tokens=2, provider_cost_usd="0.01")))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    import app.services.ai_runtime_service as rt
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    send_message(db, actor=actor, conversation_id=conv.id, content="hi", provider=provider)
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    ev = [e for e in usage_events if e.request_status == "success"][0]
    # provider cost 0.01 USD * 16000 * 1.2 = 192 IDR
    assert ev.estimated_cost_idr == Decimal("192.00")


def test_unknown_usage_cost_components_blocked(monkeypatch) -> None:
    s = _settings()
    _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(input_tokens=1, output_tokens=1, total_tokens=2, has_unknown_cost_components=True)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    import app.services.ai_runtime_service as rt
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hi", provider=provider)
    assert e.value.code == "ai_cost_reconciliation_required"
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    assert any(ev.request_status == "timeout" and ev.pricing_source == "ambiguous_cost_unreconciled" for ev in usage_events)


def test_timeout_ambiguous_reserves_cost_and_blocks_next(monkeypatch) -> None:
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    from app.services.ai.errors import AIProviderTimeoutError
    provider = FakeProvider(exc=AIProviderTimeoutError(safe_message="timeout", code="ai_timeout"))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)

    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_cost_reconciliation_required"
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    assert any(ev.request_status == "timeout" and ev.estimated_cost_idr is not None and ev.pricing_source == "ambiguous_cost_unreconciled" for ev in usage_events)

    # next request should be blocked due to unresolved ambiguous cost
    provider2 = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    # simulate snapshot seeing unresolved ambiguous row by patching snapshot
    monkeypatch.setattr(rt, "_budget_snapshot", lambda db, pricing_validated, pricing_source: BudgetSnapshot(100000,80000,20000,50000,70000,Decimal("100.00"),Decimal("79900.00"),True,pricing_source,True))
    with pytest.raises(AIRuntimeError) as e2:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello again", provider=provider2)
    assert e2.value.code == "ai_cost_reconciliation_required"
    assert provider2.calls == []


def test_commit_failure_after_provider_success_keeps_reserved_cost(monkeypatch) -> None:
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(10,20,30)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)

    real_commit = db.commit
    state = {"n": 0}
    def flaky_commit():
        state["n"] += 1
        # 1st commit = durable reservation before provider call (must succeed)
        # 2nd commit = finalize after provider success (simulate failure)
        if state["n"] == 2:
            raise RuntimeError("db commit failed")
        return real_commit()
    db.commit = flaky_commit  # type: ignore

    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_cost_reconciliation_required"
    # reservation row was committed before provider call and must remain ambiguous/counted
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    assert any(ev.request_status == "timeout" and ev.pricing_source == "ambiguous_cost_unreconciled" and ev.estimated_cost_idr is not None for ev in usage_events)
    assert len(provider.calls) == 1


def test_no_fallback_to_global_model(monkeypatch) -> None:
    s = _settings(openrouter_model_char="", openrouter_model="legacy-global-model")
    _patch_common(monkeypatch, settings=s)
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="legacy-global-model", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    import app.services.ai_runtime_service as rt
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_model_not_configured"
    assert provider.calls == []

def test_input_estimation_more_conservative_than_chars_div_3() -> None:
    text = "halo dunia ini pesan uji"  # 24 chars
    est = _estimate_text_tokens(text)
    chars_div_3 = max(1, int(math.ceil(len(text) / 3)))
    assert est > chars_div_3


def test_output_cap_sent_to_provider(monkeypatch) -> None:
    s = _settings(openrouter_max_estimated_output_tokens=123)
    _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    import app.services.ai_runtime_service as rt
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    send_message(db, actor=actor, conversation_id=conv.id, content="hi", provider=provider)
    assert provider.calls[0].max_tokens == 123


def test_concurrency_lock_serializes_requests(monkeypatch) -> None:
    import threading, time
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)

    state = {"active": 0, "max_active": 0}
    lock = threading.Lock()

    def acquire():
        # simulate global lock behavior (unit-level only; not PG proof)
        lock.acquire()
        state["active"] += 1
        state["max_active"] = max(state["max_active"], state["active"])
        return object()
    def release(_conn):
        state["active"] -= 1
        lock.release()
    monkeypatch.setattr(rt, "_acquire_budget_lock_conn", acquire)
    monkeypatch.setattr(rt, "_release_budget_lock_conn", release)

    class SlowProvider:
        def chat(self, request):
            time.sleep(0.05)
            return AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2))

    results = []
    def worker():
        db = FakeDB()
        try:
            send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=SlowProvider())
            results.append("ok")
        except Exception as e:
            results.append(type(e).__name__)
    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()
    assert results.count("ok") == 2
    assert state["max_active"] == 1


def test_reservation_committed_before_provider_call(monkeypatch) -> None:
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(10,20,30)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    commits_at_call = {}
    orig_chat = provider.chat
    def tracked_chat(req):
        commits_at_call["commits"] = db.commits
        rows = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
        commits_at_call["reserved_rows"] = [(o.request_status, o.pricing_source, o.estimated_cost_idr) for o in rows]
        return orig_chat(req)
    provider.chat = tracked_chat  # type: ignore
    send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert commits_at_call["commits"] >= 1
    assert len(commits_at_call["reserved_rows"]) == 1
    status, pricing_source, cost = commits_at_call["reserved_rows"][0]
    assert status == "timeout"
    assert pricing_source == "ambiguous_cost_unreconciled"
    assert cost is not None


def test_provider_not_called_when_reservation_commit_fails(monkeypatch) -> None:
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    def fail_commit():
        db.rollbacks += 1
        raise RuntimeError("commit failed")
    db.commit = fail_commit  # type: ignore
    with pytest.raises(Exception):
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert provider.calls == []


def test_ambiguous_transport_error_keeps_reservation_no_retry(monkeypatch) -> None:
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    from app.services.ai.errors import AIProviderUnavailableError
    provider = FakeProvider(exc=AIProviderUnavailableError(safe_message="ambiguous", code="ai_unavailable_ambiguous", retryable=False))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_cost_reconciliation_required"
    assert len(provider.calls) == 1
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    assert any(ev.request_status == "timeout" and ev.pricing_source == "ambiguous_cost_unreconciled" and ev.estimated_cost_idr is not None for ev in usage_events)


def test_reservation_not_double_counted_on_success(monkeypatch) -> None:
    # same row transitions timeout->success; only one usage event object exists
    s = _settings()
    _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    provider = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(10,20,30)))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr("app.services.ai_runtime_service._conversation_for_user", lambda db, conversation_id, user: conv)
    send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    unique = list({id(o): o for o in usage_events}.values())
    assert len(unique) == 1
    assert unique[0].request_status == "success"


def test_pre_provider_local_failure_releases_reservation(monkeypatch) -> None:
    # if reservation committed but provider was never called, release reservation (definitive no-cost)
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)

    class BrokenProvider:
        def chat(self, request):
            raise AssertionError("provider should not be called")

    # Force failure after reservation commit but before provider call by making provider construction fail.
    monkeypatch.setattr(rt, "OpenRouterProvider", lambda settings=None: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=None)
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    unique = list({id(o): o for o in usage_events}.values())
    assert len(unique) == 1
    assert unique[0].request_status == "cancelled"


def test_provider_request_error_ambiguous_no_retry() -> None:
    # P0-3: transport RequestError is ambiguous (may have been sent) => no retry.
    import httpx
    from app.services.ai.openrouter_provider import OpenRouterProvider
    from app.services.ai.errors import AIProviderUnavailableError

    class DummySettings:
        openrouter_timeout_seconds = 1.0
        openrouter_max_retries = 2
        openrouter_base_url = "https://openrouter.ai/api/v1"
        openrouter_site_url = ""
        openrouter_app_name = "test"
        def get_openrouter_api_key(self): return "test-key"
        def openrouter_base_url_normalized(self): return "https://openrouter.ai/api/v1"

    calls = {"n": 0}
    def handler(request: httpx.Request):
        calls["n"] += 1
        raise httpx.ConnectError("boom", request=request)

    transport = httpx.MockTransport(handler)
    provider = OpenRouterProvider(settings=DummySettings(), transport=transport)
    req = AIChatRequest(model="m", messages=[ProviderMessage(role="user", content="hi")], max_tokens=5)
    with pytest.raises(AIProviderUnavailableError) as e:
        provider.chat(req)
    assert e.value.code == "ai_unavailable_ambiguous"
    assert calls["n"] == 1


def test_provider_502_503_504_no_retry_and_ambiguous() -> None:
    import httpx
    from app.services.ai.openrouter_provider import OpenRouterProvider
    from app.services.ai.errors import AIProviderUnavailableError

    class DummySettings:
        openrouter_timeout_seconds = 1.0
        openrouter_max_retries = 3
        openrouter_base_url = "https://openrouter.ai/api/v1"
        openrouter_site_url = ""
        openrouter_app_name = "test"
        def get_openrouter_api_key(self): return "test-key"
        def openrouter_base_url_normalized(self): return "https://openrouter.ai/api/v1"

    for status_code in (502, 503, 504):
        calls = {"n": 0}
        def handler(request: httpx.Request, status_code=status_code):
            calls["n"] += 1
            return httpx.Response(status_code, json={"error": {"message": "gateway"}})
        transport = httpx.MockTransport(handler)
        provider = OpenRouterProvider(settings=DummySettings(), transport=transport)
        req = AIChatRequest(model="m", messages=[ProviderMessage(role="user", content="hi")], max_tokens=5)
        with pytest.raises(AIProviderUnavailableError) as e:
            provider.chat(req)
        assert e.value.code == "ai_provider_5xx_ambiguous"
        assert e.value.retryable is False
        assert e.value.status_code == status_code
        assert calls["n"] == 1


def test_runtime_5xx_keeps_reservation_ambiguous(monkeypatch) -> None:
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    from app.services.ai.errors import AIProviderUnavailableError
    provider = FakeProvider(exc=AIProviderUnavailableError(safe_message="5xx", code="ai_provider_5xx_ambiguous", status_code=503, retryable=False))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_cost_reconciliation_required"
    assert len(provider.calls) == 1
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    unique = list({id(o): o for o in usage_events}.values())
    assert len(unique) == 1
    assert unique[0].request_status == "timeout"
    assert unique[0].pricing_source == "ambiguous_cost_unreconciled"
    assert unique[0].estimated_cost_idr is not None


def test_lock_release_success_closes_connection(monkeypatch) -> None:
    import app.services.ai_runtime_service as rt

    class DummyConn:
        def __init__(self):
            self.calls = []
            self.closed = False
            self.invalidated = False
        def execute(self, sql, params=None):
            self.calls.append((str(sql), params))
            return None
        def commit(self):
            self.calls.append(("commit", None))
        def rollback(self):
            self.calls.append(("rollback", None))
        def invalidate(self):
            self.invalidated = True
            self.calls.append(("invalidate", None))
        def close(self):
            self.closed = True
            self.calls.append(("close", None))

    conn = DummyConn()
    rt._release_budget_lock_conn(conn)
    assert conn.closed is True
    assert conn.invalidated is False
    assert any("pg_advisory_unlock" in c[0] for c in conn.calls)
    assert ("commit", None) in conn.calls


def test_lock_release_failure_invalidates_connection(monkeypatch) -> None:
    import app.services.ai_runtime_service as rt

    class DummyConn:
        def __init__(self):
            self.calls = []
            self.closed = False
            self.invalidated = False
        def execute(self, sql, params=None):
            s = str(sql)
            self.calls.append((s, params))
            if "pg_advisory_unlock(" in s:
                raise RuntimeError("unlock failed")
            return None
        def commit(self):
            self.calls.append(("commit", None))
        def rollback(self):
            self.calls.append(("rollback", None))
        def invalidate(self):
            self.invalidated = True
            self.calls.append(("invalidate", None))
        def close(self):
            self.closed = True
            self.calls.append(("close", None))

    conn = DummyConn()
    with pytest.raises(RuntimeError):
        rt._release_budget_lock_conn(conn)
    assert conn.invalidated is True
    assert conn.closed is True
    # best-effort unlock_all attempted
    assert any("pg_advisory_unlock_all" in c[0] for c in conn.calls)


def test_provider_http_200_malformed_json_is_ambiguous_no_retry() -> None:
    import httpx
    from app.services.ai.openrouter_provider import OpenRouterProvider
    from app.services.ai.errors import AIProviderBadResponseError

    class DummySettings:
        openrouter_timeout_seconds = 1.0
        openrouter_max_retries = 3
        openrouter_base_url = "https://openrouter.ai/api/v1"
        openrouter_site_url = ""
        openrouter_app_name = "test"
        def get_openrouter_api_key(self): return "test-key"
        def openrouter_base_url_normalized(self): return "https://openrouter.ai/api/v1"

    calls = {"n": 0}
    def handler(request: httpx.Request):
        calls["n"] += 1
        return httpx.Response(200, content=b"not-json")
    provider = OpenRouterProvider(settings=DummySettings(), transport=httpx.MockTransport(handler))
    req = AIChatRequest(model="m", messages=[ProviderMessage(role="user", content="hi")], max_tokens=5)
    with pytest.raises(AIProviderBadResponseError) as e:
        provider.chat(req)
    assert e.value.ambiguous is True
    assert e.value.status_code == 200
    assert calls["n"] == 1


def test_provider_http_200_invalid_shape_is_ambiguous() -> None:
    import httpx
    from app.services.ai.openrouter_provider import OpenRouterProvider
    from app.services.ai.errors import AIProviderBadResponseError

    class DummySettings:
        openrouter_timeout_seconds = 1.0
        openrouter_max_retries = 0
        openrouter_base_url = "https://openrouter.ai/api/v1"
        openrouter_site_url = ""
        openrouter_app_name = "test"
        def get_openrouter_api_key(self): return "test-key"
        def openrouter_base_url_normalized(self): return "https://openrouter.ai/api/v1"

    calls = {"n": 0}
    def handler(request: httpx.Request):
        calls["n"] += 1
        return httpx.Response(200, json={"oops": True})
    provider = OpenRouterProvider(settings=DummySettings(), transport=httpx.MockTransport(handler))
    req = AIChatRequest(model="m", messages=[ProviderMessage(role="user", content="hi")], max_tokens=5)
    with pytest.raises(AIProviderBadResponseError) as e:
        provider.chat(req)
    assert e.value.ambiguous is True
    assert calls["n"] == 1


def test_provider_http_200_empty_body_is_ambiguous() -> None:
    import httpx
    from app.services.ai.openrouter_provider import OpenRouterProvider
    from app.services.ai.errors import AIProviderBadResponseError

    class DummySettings:
        openrouter_timeout_seconds = 1.0
        openrouter_max_retries = 0
        openrouter_base_url = "https://openrouter.ai/api/v1"
        openrouter_site_url = ""
        openrouter_app_name = "test"
        def get_openrouter_api_key(self): return "test-key"
        def openrouter_base_url_normalized(self): return "https://openrouter.ai/api/v1"

    calls = {"n": 0}
    def handler(request: httpx.Request):
        calls["n"] += 1
        return httpx.Response(200, content=b"")
    provider = OpenRouterProvider(settings=DummySettings(), transport=httpx.MockTransport(handler))
    req = AIChatRequest(model="m", messages=[ProviderMessage(role="user", content="hi")], max_tokens=5)
    with pytest.raises(AIProviderBadResponseError) as e:
        provider.chat(req)
    assert e.value.ambiguous is True
    assert calls["n"] == 1


def test_runtime_http_200_bad_response_keeps_reservation_and_blocks(monkeypatch) -> None:
    s = _settings()
    rt = _patch_common(monkeypatch, settings=s, spent=Decimal("0"))
    from app.services.ai.errors import AIProviderBadResponseError
    provider = FakeProvider(exc=AIProviderBadResponseError(safe_message="bad", code="ai_bad_response", status_code=200, retryable=False, ambiguous=True))
    db = FakeDB()
    actor = _actor(); conv = _conversation("char"); conv.user_id = actor.id
    monkeypatch.setattr(rt, "_conversation_for_user", lambda db, conversation_id, user: conv)
    with pytest.raises(AIRuntimeError) as e:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello", provider=provider)
    assert e.value.code == "ai_cost_reconciliation_required"
    assert len(provider.calls) == 1
    usage_events = [o for o in db.added if o.__class__.__name__ == "AIUsageEvent"]
    unique = list({id(o): o for o in usage_events}.values())
    assert len(unique) == 1
    ev = unique[0]
    assert ev.request_status == "timeout"
    assert ev.pricing_source == "ambiguous_cost_unreconciled"
    assert ev.estimated_cost_idr is not None

    # unresolved reservation blocks next request (all agents)
    provider2 = FakeProvider(response=AIChatResponse(provider="openrouter", model="openai/gpt-6-luna", output_text="ok", usage=AIUsage(1,1,2)))
    monkeypatch.setattr(rt, "_budget_snapshot", lambda db, pricing_validated, pricing_source: BudgetSnapshot(100000,80000,20000,50000,70000,Decimal("100.00"),Decimal("79900.00"),True,pricing_source,True))
    with pytest.raises(AIRuntimeError) as e2:
        send_message(db, actor=actor, conversation_id=conv.id, content="hello again", provider=provider2)
    assert e2.value.code == "ai_cost_reconciliation_required"
    assert provider2.calls == []
