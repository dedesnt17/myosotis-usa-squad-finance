from __future__ import annotations

from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app as main_app
from app.models.ai import AIConversation, AIMessage, AIUsageEvent
from app.models.identity import Agent, User
from app.services import ai_runtime_service
from app.services.ai.errors import AIProviderTimeoutError, AIProviderBadResponseError
from app.services.ai.types import AIChatResponse, AIUsage

ALLOWED_ORIGIN = "http://localhost:3000"


class FakeProvider:
    provider_name = "openrouter"

    def __init__(self, *, text="Halo dari Char", fail=None, usage=None, model="test-model"):
        self.text = text
        self.fail = fail
        self.usage = usage or AIUsage(input_tokens=10, output_tokens=20, total_tokens=30)
        self.model = model
        self.calls = []

    def chat(self, request):
        self.calls.append(request)
        if self.fail:
            raise self.fail
        return AIChatResponse(
            provider="openrouter",
            model=self.model,
            output_text=self.text,
            finish_reason="stop",
            usage=self.usage,
            raw_id="gen-test",
            metadata={"status_code": 200},
        )


def _make_user(db: Session, *, username: str, role: str, password: str = "Pass!12345") -> User:
    from app.core.security import hash_password

    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        existing.role = role
        existing.is_active = True
        existing.password_hash = hash_password(password)
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing
    if role == "management":
        mgmt = db.execute(select(User).where(User.role == "management", User.is_active.is_(True))).scalar_one_or_none()
        if mgmt:
            mgmt.username = username
            mgmt.password_hash = hash_password(password)
            mgmt.is_active = True
            db.add(mgmt)
            db.commit()
            db.refresh(mgmt)
            return mgmt
    # F2-B2 invariant: only one active owner allowed.
    if role == "owner":
        existing_owner = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one_or_none()
        if existing_owner is not None:
            existing_owner.username = username
            existing_owner.password_hash = hash_password(password)
            existing_owner.display_name = username
            existing_owner.is_active = True
            db.add(existing_owner)
            db.commit()
            db.refresh(existing_owner)
            return existing_owner
    user = User(id=uuid4(), username=username, password_hash=hash_password(password), display_name=username, role=role, is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _ensure_agent(db: Session, key: str) -> Agent:
    row = db.execute(select(Agent).where(Agent.key == key)).scalar_one_or_none()
    if row:
        row.is_active = True
        db.add(row)
        db.commit()
        db.refresh(row)
        return row
    row = Agent(key=key, display_name=key.title(), role_description=f"{key} agent", access_scope="finance_draft_only" if key == "char" else ("finance_readonly" if key == "racha" else "content_draft_only"), is_active=True)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def _client(test_engine):
    def override_get_db():
        db = Session(test_engine)
        try:
            yield db
        finally:
            db.close()

    main_app.dependency_overrides[get_db] = override_get_db
    return TestClient(main_app, base_url="http://testserver")


def _csrf(client: TestClient) -> str:
    r = client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    return r.json()["csrf_token"]


def _login(client: TestClient, username: str, password: str = "Pass!12345"):
    token = _csrf(client)
    return client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: token, "Origin": ALLOWED_ORIGIN},
    )


def _headers(client: TestClient) -> dict[str, str]:
    return {
        AUTH_SECURITY_SETTINGS.csrf_header_name: client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name),
        "Origin": ALLOWED_ORIGIN,
    }


def _set_validated_pricing(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "openrouter_pricing_validated", True)
    monkeypatch.setattr(settings, "openrouter_pricing_source", "owner_validated_test")
    monkeypatch.setattr(settings, "openrouter_pricing_validated_at", "2026-12-22T00:00:00Z")
    # Per-agent models (no global fallback)
    monkeypatch.setattr(settings, "openrouter_model_char", "test-model-char")
    monkeypatch.setattr(settings, "openrouter_model_ran", "test-model-ran")
    monkeypatch.setattr(settings, "openrouter_model_racha", "test-model-racha")
    # Per-model pricing map (USD/1M) + validated FX + conservative buffer
    monkeypatch.setattr(settings, "openrouter_model_pricing_json", '{"test-model-char":{"input_usd_per_1m":0.10,"output_usd_per_1m":0.20},"test-model-ran":{"input_usd_per_1m":0.10,"output_usd_per_1m":0.20},"test-model-racha":{"input_usd_per_1m":0.10,"output_usd_per_1m":0.20}}')
    monkeypatch.setattr(settings, "openrouter_fx_usd_idr", 16000.0)
    monkeypatch.setattr(settings, "openrouter_fx_source", "owner_validated_fx")
    monkeypatch.setattr(settings, "openrouter_fx_validated_at", "2026-12-22T00:00:00Z")
    monkeypatch.setattr(settings, "openrouter_pricing_safety_buffer_pct", 0.20)
    monkeypatch.setattr(settings, "openrouter_max_estimated_output_tokens", 64)
    # legacy fields cleared (no fallback)
    monkeypatch.setattr(settings, "openrouter_model", "")
    monkeypatch.setattr(settings, "openrouter_price_input_idr_per_1m", None)
    monkeypatch.setattr(settings, "openrouter_price_output_idr_per_1m", None)


def _set_unvalidated_pricing(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "openrouter_pricing_validated", False)
    monkeypatch.setattr(settings, "openrouter_pricing_source", "")
    monkeypatch.setattr(settings, "openrouter_pricing_validated_at", "")
    monkeypatch.setattr(settings, "openrouter_model_char", "test-model-char")
    monkeypatch.setattr(settings, "openrouter_model_ran", "test-model-ran")
    monkeypatch.setattr(settings, "openrouter_model_racha", "test-model-racha")
    monkeypatch.setattr(settings, "openrouter_model_pricing_json", "")
    monkeypatch.setattr(settings, "openrouter_fx_usd_idr", None)
    monkeypatch.setattr(settings, "openrouter_fx_source", "")
    monkeypatch.setattr(settings, "openrouter_fx_validated_at", "")
    monkeypatch.setattr(settings, "openrouter_model", "")
    monkeypatch.setattr(settings, "openrouter_price_input_idr_per_1m", None)
    monkeypatch.setattr(settings, "openrouter_price_output_idr_per_1m", None)


def test_create_list_read_conversation_owner_only(test_engine):
    with Session(test_engine) as db:
        _make_user(db, username="owner_ai_conv", role="owner")
        _ensure_agent(db, "char")
    client = _client(test_engine)
    assert _login(client, "owner_ai_conv").status_code == 200

    r = client.post("/api/v1/ai/conversations", json={"agent_key": "char", "title": "Halo"}, headers=_headers(client))
    assert r.status_code == 201
    conv = r.json()
    assert conv["agent_key"] == "char"
    conv_id = conv["id"]

    r = client.get("/api/v1/ai/conversations")
    assert r.status_code == 200
    assert any(x["id"] == conv_id for x in r.json()["items"])

    r = client.get(f"/api/v1/ai/conversations/{conv_id}")
    assert r.status_code == 200
    assert r.json()["conversation"]["id"] == conv_id
    assert r.json()["messages"] == []


def test_management_forbidden_on_ai_endpoints(test_engine):
    with Session(test_engine) as db:
        _make_user(db, username="owner_ai_mgmt", role="owner")
        _make_user(db, username="mgmt_ai_mgmt", role="management")
        _ensure_agent(db, "char")
    client = _client(test_engine)
    assert _login(client, "mgmt_ai_mgmt").status_code == 200

    r = client.get("/api/v1/ai/conversations")
    assert r.status_code == 403
    r = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client))
    assert r.status_code == 403


def test_unauthorized_ai_endpoints_rejected(test_engine):
    client = _client(test_engine)
    r = client.get("/api/v1/ai/conversations")
    assert r.status_code == 401


def test_conversation_isolated_between_users(test_engine):
    # F2-B2 invariant: only one active owner exists. Isolation is still enforced:
    # a conversation owned by another user must not be readable by the active owner.
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_ai_iso_a", role="owner")
        other = _make_user(db, username="mgmt_ai_iso_b", role="management")
        _ensure_agent(db, "char")
        # create conversation owned by different (non-owner) user directly
        from app.models.ai import AIConversation
        other_conv = AIConversation(user_id=other.id, agent_key="char", title="other", status="active")
        db.add(other_conv)
        db.commit()
        db.refresh(other_conv)
        other_conv_id = str(other_conv.id)
    client = _client(test_engine)
    assert _login(client, "owner_ai_iso_a").status_code == 200
    r = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client))
    assert r.status_code == 201
    conv_id = r.json()["id"]
    assert conv_id != other_conv_id

    # owner cannot read other user's conversation (404, no leak)
    r = client.get(f"/api/v1/ai/conversations/{other_conv_id}")
    assert r.status_code == 404
    # owner cannot send to other user's conversation
    r = client.post(f"/api/v1/ai/conversations/{other_conv_id}/messages", json={"content": "hi"}, headers=_headers(client))
    assert r.status_code == 404


def test_mutating_ai_endpoint_requires_csrf(test_engine):
    with Session(test_engine) as db:
        _make_user(db, username="owner_ai_csrf", role="owner")
        _ensure_agent(db, "char")
    client = _client(test_engine)
    assert _login(client, "owner_ai_csrf").status_code == 200
    r = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers={"Origin": ALLOWED_ORIGIN})
    assert r.status_code == 403


def test_send_message_blocked_when_pricing_not_validated(test_engine, monkeypatch):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_ai_block_price", role="owner")
        _ensure_agent(db, "char")
    _set_unvalidated_pricing(monkeypatch)
    client = _client(test_engine)
    assert _login(client, "owner_ai_block_price").status_code == 200
    conv = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client)).json()

    fake = FakeProvider(text="should not be called")
    monkeypatch.setattr(ai_runtime_service, "OpenRouterProvider", lambda settings: fake)
    r = client.post(f"/api/v1/ai/conversations/{conv['id']}/messages", json={"content": "Halo"}, headers=_headers(client))
    assert r.status_code == 409
    body = r.json()
    assert body["detail"]["code"] == "ai_pricing_not_validated"
    assert fake.calls == []

    with Session(test_engine) as db:
        usage = db.execute(select(AIUsageEvent).where(AIUsageEvent.request_status == "blocked_policy")).scalars().all()
        assert len(usage) >= 1
        msgs = db.execute(select(AIMessage).where(AIMessage.conversation_id == conv["id"])).scalars().all()
        assert msgs == []


def test_send_message_success_stores_messages_usage_and_history(test_engine, monkeypatch):
    with Session(test_engine) as db:
        _make_user(db, username="owner_ai_ok", role="owner")
        _ensure_agent(db, "char")
    _set_validated_pricing(monkeypatch)
    client = _client(test_engine)
    assert _login(client, "owner_ai_ok").status_code == 200
    conv = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client)).json()

    fake = FakeProvider(text="Jawaban Char", usage=AIUsage(input_tokens=11, output_tokens=9, total_tokens=20))
    monkeypatch.setattr(ai_runtime_service, "OpenRouterProvider", lambda settings: fake)
    r = client.post(f"/api/v1/ai/conversations/{conv['id']}/messages", json={"content": "Buat draft"}, headers=_headers(client))
    assert r.status_code == 200
    data = r.json()
    assert data["assistant_message"]["content"] == "Jawaban Char"
    assert data["usage"]["total_tokens"] == 20
    assert data["usage"]["estimated_cost_idr"] is not None
    assert data["budget"]["pricing_validated"] is True

    # provider got history-shaped messages
    sent = fake.calls[0].messages
    assert sent[0].role == "system"
    assert "Char" in sent[0].content
    assert sent[-1].role == "user"
    assert sent[-1].content == "Buat draft"

    # second call includes history
    fake2 = FakeProvider(text="Jawaban kedua", usage=AIUsage(input_tokens=5, output_tokens=5, total_tokens=10))
    monkeypatch.setattr(ai_runtime_service, "OpenRouterProvider", lambda settings: fake2)
    r2 = client.post(f"/api/v1/ai/conversations/{conv['id']}/messages", json={"content": "Lanjut"}, headers=_headers(client))
    assert r2.status_code == 200
    sent2 = fake2.calls[0].messages
    assert [m.role for m in sent2] == ["system", "user", "assistant", "user"]

    detail = client.get(f"/api/v1/ai/conversations/{conv['id']}")
    assert detail.status_code == 200
    msgs = detail.json()["messages"]
    assert len(msgs) == 4
    assert msgs[0]["role"] == "user"
    assert msgs[1]["role"] == "assistant"


def test_provider_failure_stores_user_message_and_failed_usage(test_engine, monkeypatch):
    with Session(test_engine) as db:
        _make_user(db, username="owner_ai_fail", role="owner")
        _ensure_agent(db, "char")
    _set_validated_pricing(monkeypatch)
    client = _client(test_engine)
    assert _login(client, "owner_ai_fail").status_code == 200
    conv = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client)).json()

    fake = FakeProvider(fail=AIProviderTimeoutError(safe_message="AI provider request timed out. Please try again after checking status.", code="ai_timeout", retryable=False))
    monkeypatch.setattr(ai_runtime_service, "OpenRouterProvider", lambda settings: fake)
    r = client.post(f"/api/v1/ai/conversations/{conv['id']}/messages", json={"content": "Halo"}, headers=_headers(client))
    # Timeout is ambiguous (provider may have charged) => fail-closed with reconciliation required.
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ai_cost_reconciliation_required"

    with Session(test_engine) as db:
        msgs = db.execute(select(AIMessage).where(AIMessage.conversation_id == conv["id"])).scalars().all()
        assert len(msgs) == 1
        assert msgs[0].role == "user"
        usage = db.execute(select(AIUsageEvent).where(AIUsageEvent.conversation_id == conv["id"], AIUsageEvent.request_status == "timeout")).scalars().all()
        assert len(usage) == 1
        assert usage[0].estimated_cost_idr is not None
        assert usage[0].pricing_source == ai_runtime_service.AMBIGUOUS_COST_MARKER


def test_unknown_token_usage_blocked_when_pricing_validated(test_engine, monkeypatch):
    with Session(test_engine) as db:
        _make_user(db, username="owner_ai_notokens", role="owner")
        _ensure_agent(db, "char")
    _set_validated_pricing(monkeypatch)
    client = _client(test_engine)
    assert _login(client, "owner_ai_notokens").status_code == 200
    conv = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client)).json()

    fake = FakeProvider(text="ok", usage=AIUsage(input_tokens=None, output_tokens=None, total_tokens=None))
    monkeypatch.setattr(ai_runtime_service, "OpenRouterProvider", lambda settings: fake)
    r = client.post(f"/api/v1/ai/conversations/{conv['id']}/messages", json={"content": "Halo"}, headers=_headers(client))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ai_cost_reconciliation_required"

    with Session(test_engine) as db:
        msgs = db.execute(select(AIMessage).where(AIMessage.conversation_id == conv["id"])).scalars().all()
        assert len(msgs) == 1  # user message stored, no assistant
        usage = db.execute(select(AIUsageEvent).where(AIUsageEvent.conversation_id == conv["id"], AIUsageEvent.request_status == "timeout")).scalars().all()
        assert len(usage) == 1
        assert usage[0].estimated_cost_idr is not None
        assert usage[0].pricing_source == ai_runtime_service.AMBIGUOUS_COST_MARKER


def test_budget_warning_returned_when_spent_above_threshold(test_engine, monkeypatch):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_ai_warn", role="owner")
        _ensure_agent(db, "char")
        # Global budget scope: compute delta from current spent so test is stable in shared test DB.
        from sqlalchemy import func
        month_start = ai_runtime_service._now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent = db.execute(select(func.coalesce(func.sum(AIUsageEvent.estimated_cost_idr), 0)).where(AIUsageEvent.created_at >= month_start, AIUsageEvent.request_status == "success", AIUsageEvent.estimated_cost_idr.is_not(None))).scalar_one()
        spent_dec = Decimal(str(spent))
        target = Decimal("50000.00")
        if spent_dec < target:
            db.add(AIUsageEvent(user_id=owner.id, conversation_id=None, agent_key="char", provider="openrouter", model="m", input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_idr=(target - spent_dec), pricing_source="owner_validated_test", request_status="success", correlation_id=uuid4()))
            db.commit()
    _set_validated_pricing(monkeypatch)
    client = _client(test_engine)
    assert _login(client, "owner_ai_warn").status_code == 200
    conv = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client)).json()

    fake = FakeProvider(text="ok", usage=AIUsage(input_tokens=10, output_tokens=10, total_tokens=20))
    monkeypatch.setattr(ai_runtime_service, "OpenRouterProvider", lambda settings: fake)
    r = client.post(f"/api/v1/ai/conversations/{conv['id']}/messages", json={"content": "Halo"}, headers=_headers(client))
    assert r.status_code == 200
    assert "warning_50000" in r.json()["budget"]["warnings"]


def test_concurrent_budget_requests_do_not_exceed_hard_cap(test_engine, monkeypatch):
    # Global advisory lock should serialize budget checks; with near-cap budget only one should pass.
    # Preflight now uses conservative max-estimated cost (not token-only actual small cost).
    import threading
    from app.core.ai_budget_policy import AI_BUDGET_POLICY

    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_ai_conc", role="owner")
        _ensure_agent(db, "char")
        # Seed to just below hard cap so only one request can fit under conservative preflight.
        from sqlalchemy import func
        month_start = ai_runtime_service._now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent = db.execute(select(func.coalesce(func.sum(AIUsageEvent.estimated_cost_idr), 0)).where(AIUsageEvent.created_at >= month_start, AIUsageEvent.request_status == "success", AIUsageEvent.estimated_cost_idr.is_not(None))).scalar_one()
        spent_dec = Decimal(str(spent))
        # Leave room for exactly one conservative preflight+actual small request.
        one_cost = Decimal("50.00")
        target = Decimal(str(AI_BUDGET_POLICY.internal_hard_cap_idr)) - one_cost
        if spent_dec < target:
            db.add(AIUsageEvent(user_id=owner.id, conversation_id=None, agent_key="char", provider="openrouter", model="m", input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_idr=(target - spent_dec), pricing_source="owner_validated_test", request_status="success", correlation_id=uuid4()))
            db.commit()
        conv = AIConversation(user_id=owner.id, agent_key="char", title="conc", status="active")
        db.add(conv)
        db.commit()
        db.refresh(conv)
        conv_id = conv.id
        owner_id = owner.id

    _set_validated_pricing(monkeypatch)
    # Keep max output small so one request can fit in the reserved room.
    settings = get_settings()
    monkeypatch.setattr(settings, "openrouter_max_estimated_output_tokens", 16)
    results = []

    def worker():
        db = Session(test_engine)
        try:
            actor = db.execute(select(User).where(User.id == owner_id)).scalar_one()
            fake = FakeProvider(text="ok", usage=AIUsage(input_tokens=10, output_tokens=10, total_tokens=20))
            try:
                r = ai_runtime_service.send_message(db, actor=actor, conversation_id=conv_id, content="Halo", provider=fake)
                results.append(("ok", r["usage"]["estimated_cost_idr"]))
            except Exception as e:
                code = getattr(e, "code", None) or (e.detail.get("code") if isinstance(getattr(e, "detail", None), dict) else None)
                results.append(("err", code))
        finally:
            db.close()

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start(); t2.start(); t1.join(); t2.join()

    assert len(results) == 2
    # With lock + cap, we should not exceed hard cap.
    with Session(test_engine) as db:
        from sqlalchemy import func
        month_start = ai_runtime_service._now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent = db.execute(select(func.coalesce(func.sum(AIUsageEvent.estimated_cost_idr), 0)).where(AIUsageEvent.created_at >= month_start, AIUsageEvent.request_status.in_(["success","timeout"]), AIUsageEvent.estimated_cost_idr.is_not(None))).scalar_one()
        assert Decimal(str(spent)) <= Decimal("80000.00") + Decimal("0.10")
    assert any(r[0] == "ok" for r in results)


def test_budget_hard_cap_blocks_request(test_engine, monkeypatch):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_ai_cap", role="owner")
        _ensure_agent(db, "char")
        # Global budget scope: top up to hard cap regardless of prior test usage.
        from sqlalchemy import func
        month_start = ai_runtime_service._now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        spent = db.execute(select(func.coalesce(func.sum(AIUsageEvent.estimated_cost_idr), 0)).where(AIUsageEvent.created_at >= month_start, AIUsageEvent.request_status == "success", AIUsageEvent.estimated_cost_idr.is_not(None))).scalar_one()
        spent_dec = Decimal(str(spent))
        hard_cap = Decimal("80000.00")
        if spent_dec < hard_cap:
            db.add(AIUsageEvent(user_id=owner.id, conversation_id=None, agent_key="char", provider="openrouter", model="m", input_tokens=1, output_tokens=1, total_tokens=2, estimated_cost_idr=(hard_cap - spent_dec), pricing_source="owner_validated_test", request_status="success", correlation_id=uuid4()))
            db.commit()
    _set_validated_pricing(monkeypatch)
    client = _client(test_engine)
    assert _login(client, "owner_ai_cap").status_code == 200
    conv = client.post("/api/v1/ai/conversations", json={"agent_key": "char"}, headers=_headers(client)).json()

    fake = FakeProvider(text="should not run")
    monkeypatch.setattr(ai_runtime_service, "OpenRouterProvider", lambda settings: fake)
    r = client.post(f"/api/v1/ai/conversations/{conv['id']}/messages", json={"content": "Halo"}, headers=_headers(client))
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "ai_budget_hard_cap"
    assert fake.calls == []


def test_agent_key_invalid_rejected(test_engine):
    with Session(test_engine) as db:
        _make_user(db, username="owner_ai_badagent", role="owner")
        _ensure_agent(db, "char")
    client = _client(test_engine)
    assert _login(client, "owner_ai_badagent").status_code == 200
    r = client.post("/api/v1/ai/conversations", json={"agent_key": "hacker"}, headers=_headers(client))
    assert r.status_code == 422
