from __future__ import annotations

import json
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, ROUND_UP
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.agent_permissions import AgentAction, AgentDataScope
from app.core.ai_budget_policy import AI_BUDGET_POLICY
from app.core.config import get_settings
from app.core.permissions import Permission, role_has_permission
from app.models.ai import AIConversation, AIMessage, AIUsageEvent
from app.models.identity import Agent, User
from app.services.ai_finance_context import build_finance_context
from app.services.ai_draft_context import build_draft_context
from app.services.ai.errors import (
    AIConfigError,
    AIProviderAuthError,
    AIProviderBadResponseError,
    AIProviderRateLimitError,
    AIProviderRequestError,
    AIProviderTimeoutError,
    AIProviderUnavailableError,
)
from app.services.ai.openrouter_provider import OpenRouterProvider
from app.services.ai.types import AIChatRequest, AIMessage as ProviderMessage
from app.services.audit_service import record_audit_event
from app.services.authorization_service import (
    AuthorizationError,
    authorize_agent_action,
    authorize_agent_scope,
)

BUDGET_LOCK_KEY = 810081  # global workspace budget lock (session-level advisory lock)

AGENT_SYSTEM_INSTRUCTIONS: dict[str, str] = {
    "ran": (
        "You are Ran, the content operations agent for Myosotis x USA Squad. "
        "You may draft content only. You must not access or modify finance data, "
        "approve or post anything, change settings, or claim actions you did not perform. "
        "Be clear, factual, and ask for confirmation when needed."
    ),
    "char": (
        "You are Char, the finance drafting agent for Myosotis x USA Squad. "
        "You may help prepare finance drafts only. You must NEVER approve, post, reverse, "
        "change balances, change chart of accounts, change permissions, or change system configuration. "
        "All finance transactions require Owner approval and follow the existing workflow. "
        "If asked to perform a forbidden action, refuse and explain the safe next step."
    ),
    "racha": (
        "You are Racha, the finance read-only analysis agent for Myosotis x USA Squad. "
        "You may summarize and analyze finance information that is provided to you, but you must NEVER "
        "create or modify transactions, approve, post, reverse, change balances, change COA, or change configuration. "
        "Be explicit about assumptions and do not invent numbers."
    ),
}

ALLOWED_AGENT_KEYS = {"ran", "char", "racha"}


class AIRuntimeError(HTTPException):
    def __init__(self, status_code: int, detail: str, *, code: str = "ai_error"):
        super().__init__(status_code=status_code, detail={"detail": detail, "code": code})
        self.safe_detail = detail
        self.code = code


@dataclass(frozen=True)
class BudgetSnapshot:
    monthly_budget_idr: int
    hard_cap_idr: int
    reserve_idr: int
    warning_1_idr: int
    warning_2_idr: int
    spent_idr: Decimal
    remaining_to_hard_cap_idr: Decimal
    pricing_validated: bool
    pricing_source: str | None
    has_unresolved_ambiguous_cost: bool = False


def _now() -> datetime:
    return datetime.now(UTC)


def _require_ai_access(actor: User) -> None:
    # Owner-only AI workspace. Deny by default.
    if not role_has_permission(actor.role, Permission.AI_CHAT_INTERNAL_ACCESS):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden.")


def _normalize_agent_key(agent_key: str) -> str:
    key = (agent_key or "").strip().lower()
    if key not in ALLOWED_AGENT_KEYS:
        raise AIRuntimeError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid agent.", code="ai_invalid_agent")
    return key


def _resolve_agent(db: Session, *, agent_key: str) -> Agent:
    agent = db.execute(select(Agent).where(Agent.key == agent_key)).scalar_one_or_none()
    if agent is None or not bool(agent.is_active):
        raise AIRuntimeError(status.HTTP_404_NOT_FOUND, "Agent is not available.", code="ai_agent_unavailable")
    return agent


def _ensure_agent_permissions(db: Session, *, agent_key: str) -> None:
    # Backend enforcement (Phase C policy). System prompt is not security boundary.
    if agent_key == "ran":
        authorize_agent_action(db, agent_key=agent_key, action=AgentAction.CONTENT_DRAFT_CREATE, resource="content_draft")
        authorize_agent_scope(db, agent_key=agent_key, scope=AgentDataScope.CONTENT_DRAFTS)
    elif agent_key == "char":
        authorize_agent_action(db, agent_key=agent_key, action=AgentAction.FINANCE_DRAFT_CREATE, resource="transaction_draft")
        authorize_agent_scope(db, agent_key=agent_key, scope=AgentDataScope.TRANSACTIONS)
    elif agent_key == "racha":
        authorize_agent_action(db, agent_key=agent_key, action=AgentAction.FINANCE_READ, resource="financial_summary")
        authorize_agent_scope(db, agent_key=agent_key, scope=AgentDataScope.FINANCIAL_SUMMARIES)
    else:
        raise AuthorizationError()


def _get_or_create_default_agent(db: Session, *, agent_key: str) -> Agent:
    # No migration/data seeding here except minimal runtime-safe existing-row fallback? No: do not create hidden data silently.
    # Require existing active agent row.
    return _resolve_agent(db, agent_key=agent_key)


def _conversation_for_user(db: Session, *, conversation_id: UUID, user: User) -> AIConversation:
    conv = db.execute(
        select(AIConversation).where(
            AIConversation.id == conversation_id,
            AIConversation.user_id == user.id,
        )
    ).scalar_one_or_none()
    if conv is None:
        # Do not leak existence of other users' conversations.
        raise AIRuntimeError(status.HTTP_404_NOT_FOUND, "Conversation not found.", code="ai_conversation_not_found")
    return conv


def _load_history(db: Session, *, conversation_id: UUID, limit: int = 40) -> list[AIMessage]:
    rows = db.execute(
        select(AIMessage)
        .where(AIMessage.conversation_id == conversation_id)
        .order_by(AIMessage.created_at.asc(), AIMessage.id.asc())
    ).scalars().all()
    # created_at can tie (DB now() is transaction-time). Stabilize: user before assistant.
    role_order = {"system": 0, "user": 1, "assistant": 2}
    rows = sorted(rows, key=lambda m: (m.created_at, role_order.get(m.role, 9), str(m.id)))
    # Keep last N messages to bound context/cost.
    return rows[-limit:]


AMBIGUOUS_COST_MARKER = "ambiguous_cost_unreconciled"


def _budget_snapshot(db: Session, *, pricing_validated: bool, pricing_source: str | None) -> BudgetSnapshot:
    month_start = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    # Count success spend + ambiguous-timeout reservations (conservative).
    spent = db.execute(
        select(func.coalesce(func.sum(AIUsageEvent.estimated_cost_idr), 0)).where(
            AIUsageEvent.created_at >= month_start,
            AIUsageEvent.request_status.in_(["success", "timeout"]),
            AIUsageEvent.estimated_cost_idr.is_not(None),
        )
    ).scalar_one()
    ambiguous_count = db.execute(
        select(func.count()).select_from(AIUsageEvent).where(
            AIUsageEvent.created_at >= month_start,
            AIUsageEvent.request_status == "timeout",
            AIUsageEvent.estimated_cost_idr.is_not(None),
            AIUsageEvent.pricing_source == AMBIGUOUS_COST_MARKER,
        )
    ).scalar_one()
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
        has_unresolved_ambiguous_cost=int(ambiguous_count or 0) > 0,
    )


def _budget_warnings(snapshot: BudgetSnapshot) -> list[str]:
    warnings: list[str] = []
    if snapshot.spent_idr >= Decimal(snapshot.warning_2_idr):
        warnings.append("warning_70000")
    elif snapshot.spent_idr >= Decimal(snapshot.warning_1_idr):
        warnings.append("warning_50000")
    return warnings


@dataclass(frozen=True)
class ModelPricing:
    model: str
    input_idr_per_1m: Decimal
    output_idr_per_1m: Decimal
    pricing_source: str
    fx_usd_idr: Decimal
    safety_buffer_pct: Decimal


def _resolve_model_for_agent(agent_key: str, settings) -> str:
    key = _normalize_agent_key(agent_key)
    mapping = {
        "char": (getattr(settings, "openrouter_model_char", "") or "").strip(),
        "ran": (getattr(settings, "openrouter_model_ran", "") or "").strip(),
        "racha": (getattr(settings, "openrouter_model_racha", "") or "").strip(),
    }
    model = mapping.get(key, "")
    if not model:
        raise AIRuntimeError(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "AI model is not configured for this agent.",
            code="ai_model_not_configured",
        )
    return model


def _parse_decimal_positive(value: object) -> Decimal | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        dec = Decimal(str(value))
    except Exception:
        return None
    if dec <= 0:
        return None
    return dec


def _load_pricing_map(settings) -> dict[str, dict]:
    raw = (getattr(settings, "openrouter_model_pricing_json", "") or "").strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, dict] = {}
    for k, v in data.items():
        if isinstance(k, str) and isinstance(v, dict):
            out[k.strip()] = v
    return out


def _pricing_state_for_model(model: str, settings) -> tuple[bool, str | None, Decimal | None, Decimal | None, str | None]:
    """Return (ok, pricing_source, input_idr_per_1m, output_idr_per_1m, reason_if_blocked).

    Fail-closed. No guessed prices/FX. Pricing must be validated for the actual model used.
    """
    model_id = (model or "").strip()
    if not model_id:
        return False, None, None, None, "model_missing"

    validated = bool(getattr(settings, "openrouter_pricing_validated", False))
    source = (getattr(settings, "openrouter_pricing_source", "") or "").strip() or None
    validated_at = (getattr(settings, "openrouter_pricing_validated_at", "") or "").strip()
    fx = _parse_decimal_positive(getattr(settings, "openrouter_fx_usd_idr", None))
    fx_source = (getattr(settings, "openrouter_fx_source", "") or "").strip()
    fx_validated_at = (getattr(settings, "openrouter_fx_validated_at", "") or "").strip()
    buffer = _parse_decimal_positive(getattr(settings, "openrouter_pricing_safety_buffer_pct", 0.0))
    # buffer may be 0? parse_decimal_positive rejects 0; allow 0 explicitly
    raw_buffer = getattr(settings, "openrouter_pricing_safety_buffer_pct", None)
    buffer_dec: Decimal | None
    if isinstance(raw_buffer, bool) or not isinstance(raw_buffer, (int, float, str, Decimal)):
        buffer_dec = None
    else:
        try:
            buffer_dec = Decimal(str(raw_buffer))
        except Exception:
            buffer_dec = None
    if buffer_dec is None or buffer_dec < 0 or buffer_dec > Decimal("1"):
        return False, source, None, None, "safety_buffer_invalid"

    if not validated or not source or not validated_at:
        return False, source, None, None, "pricing_not_validated"
    if fx is None or not fx_source or not fx_validated_at:
        return False, source, None, None, "fx_not_validated"

    pricing_map = _load_pricing_map(settings)
    model_pricing = pricing_map.get(model_id)
    if not isinstance(model_pricing, dict):
        return False, source, None, None, "model_pricing_missing"

    in_usd = _parse_decimal_positive(model_pricing.get("input_usd_per_1m"))
    out_usd = _parse_decimal_positive(model_pricing.get("output_usd_per_1m"))
    if in_usd is None or out_usd is None:
        return False, source, None, None, "model_pricing_invalid"

    # Convert USD/1M tokens -> IDR/1M tokens, then apply conservative safety buffer.
    multiplier = fx * (Decimal("1") + buffer_dec)
    in_idr = (in_usd * multiplier)
    out_idr = (out_usd * multiplier)
    if in_idr <= 0 or out_idr <= 0:
        return False, source, None, None, "pricing_calc_invalid"

    return True, source, in_idr, out_idr, None


def _estimate_text_tokens(text: str) -> int:
    # Conservative estimate (no tokenizer dependency). Do NOT rely on chars/3 as the only guard.
    # Use chars/2 as base (overestimates for typical EN/ID), add per-message overhead, then 1.5x margin.
    if not text:
        return 8
    base = max(1, int(math.ceil(len(text) / 2)))
    return int(math.ceil((base + 16) * 1.5))


def _estimate_max_request_cost_idr(*, messages: list[ProviderMessage], max_output_tokens: int, input_idr_per_1m: Decimal, output_idr_per_1m: Decimal) -> Decimal:
    input_tokens = sum(_estimate_text_tokens(m.content) for m in messages)
    # Add protocol/request overhead margin.
    input_tokens = int(math.ceil(input_tokens * 1.2)) + 64
    output_tokens = max(1, int(max_output_tokens))
    cost = ((Decimal(input_tokens) * input_idr_per_1m) + (Decimal(output_tokens) * output_idr_per_1m)) / Decimal(1_000_000)
    # Round up to 2 decimals (conservative).
    return cost.quantize(Decimal("0.01"), rounding=ROUND_UP)


def _record_usage(
    db: Session,
    *,
    user: User,
    conversation_id: UUID | None,
    agent_key: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    total_tokens: int,
    estimated_cost_idr: Decimal | None,
    pricing_source: str | None,
    request_status: str,
    correlation_id: UUID,
) -> AIUsageEvent:
    event = AIUsageEvent(
        user_id=user.id,
        conversation_id=conversation_id,
        agent_key=agent_key,
        provider=provider,
        model=model,
        input_tokens=max(0, int(input_tokens)),
        output_tokens=max(0, int(output_tokens)),
        total_tokens=max(0, int(total_tokens)),
        estimated_cost_idr=estimated_cost_idr,
        pricing_source=pricing_source,
        request_status=request_status,
        correlation_id=correlation_id,
    )
    db.add(event)
    db.flush()
    return event


def _acquire_budget_lock_conn():
    """Acquire global budget advisory lock on a dedicated physical connection.

    The lock MUST be held on the same DB connection until explicitly released.
    Do not use Session.commit() for this lock lifecycle.
    """
    from app.core.database import engine

    conn = engine.connect()
    try:
        conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": BUDGET_LOCK_KEY})
        # pg_advisory_lock is session-level; commit ends the open SQLAlchemy tx
        # without releasing the session-level advisory lock.
        try:
            conn.commit()
        except Exception:
            # tx cleanup failed; do not return a dirty lock connection
            try:
                conn.rollback()
            except Exception:
                pass
            try:
                conn.invalidate()
            except Exception:
                pass
            try:
                conn.close()
            except Exception:
                pass
            raise
        # Keep this same physical connection open until unlock.
        return conn
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        try:
            conn.invalidate()
        except Exception:
            pass
        try:
            conn.close()
        except Exception:
            pass
        raise


def _release_budget_lock_conn(conn) -> None:
    if conn is None:
        return
    unlock_ok = False
    try:
        conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": BUDGET_LOCK_KEY})
        conn.commit()
        unlock_ok = True
    except Exception:
        # Unlock/status uncertain. Try unlock_all on same connection, then invalidate.
        try:
            conn.rollback()
        except Exception:
            pass
        try:
            conn.execute(text("SELECT pg_advisory_unlock_all()"))
            try:
                conn.commit()
            except Exception:
                pass
        except Exception:
            pass
        try:
            conn.invalidate()
        except Exception:
            pass
        raise
    finally:
        if not unlock_ok:
            # Defensive: never return possibly-locked conn to pool.
            try:
                conn.invalidate()
            except Exception:
                pass
        try:
            conn.close()
        except Exception:
            pass


def create_conversation(db: Session, *, actor: User, agent_key: str, title: str | None) -> AIConversation:
    _require_ai_access(actor)
    key = _normalize_agent_key(agent_key)
    _get_or_create_default_agent(db, agent_key=key)
    _ensure_agent_permissions(db, agent_key=key)

    now = _now()
    conv = AIConversation(
        user_id=actor.id,
        agent_key=key,
        title=title.strip() if isinstance(title, str) and title.strip() else None,
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.add(conv)
    db.flush()
    record_audit_event(
        db,
        actor_type="user",
        actor_user_id=actor.id,
        action="ai.conversation.create",
        entity_type="ai_conversation",
        entity_id=conv.id,
        source_channel="web",
        correlation_id=uuid4(),
        after={"agent_key": key, "status": conv.status},
    )
    db.commit()
    db.refresh(conv)
    return conv


def list_conversations(db: Session, *, actor: User, limit: int = 50) -> list[AIConversation]:
    _require_ai_access(actor)
    lim = max(1, min(int(limit), 200))
    return db.execute(
        select(AIConversation)
        .where(AIConversation.user_id == actor.id)
        .order_by(AIConversation.updated_at.desc(), AIConversation.created_at.desc())
        .limit(lim)
    ).scalars().all()


def get_conversation_detail(db: Session, *, actor: User, conversation_id: UUID) -> tuple[AIConversation, list[AIMessage]]:
    _require_ai_access(actor)
    conv = _conversation_for_user(db, conversation_id=conversation_id, user=actor)
    _ensure_agent_permissions(db, agent_key=conv.agent_key)
    messages = db.execute(
        select(AIMessage).where(AIMessage.conversation_id == conv.id).order_by(AIMessage.created_at.asc(), AIMessage.id.asc())
    ).scalars().all()
    role_order = {"system": 0, "user": 1, "assistant": 2}
    messages = sorted(messages, key=lambda m: (m.created_at, role_order.get(m.role, 9), str(m.id)))
    return conv, messages



def _finalize_usage_event_as_cancelled(db: Session, usage_event: AIUsageEvent) -> None:
    usage_event.request_status = "cancelled"
    usage_event.estimated_cost_idr = None
    usage_event.pricing_source = None
    db.add(usage_event)


def _mark_usage_event_ambiguous(db: Session, usage_event: AIUsageEvent, *, reserved_cost: Decimal, reason: str | None = None) -> None:
    usage_event.request_status = "timeout"
    usage_event.estimated_cost_idr = reserved_cost
    usage_event.pricing_source = AMBIGUOUS_COST_MARKER
    if reason:
        # no dedicated column; keep reason in model field not available. reason logged via audit only.
        pass
    db.add(usage_event)


def send_message(
    db: Session,
    *,
    actor: User,
    conversation_id: UUID,
    content: str,
    provider: OpenRouterProvider | None = None,
) -> dict:
    _require_ai_access(actor)
    conv = _conversation_for_user(db, conversation_id=conversation_id, user=actor)
    agent_key = _normalize_agent_key(conv.agent_key)
    _get_or_create_default_agent(db, agent_key=agent_key)
    _ensure_agent_permissions(db, agent_key=agent_key)

    clean_content = (content or "").strip()
    if not clean_content:
        raise AIRuntimeError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Message content is required.", code="ai_empty_message")
    if len(clean_content) > 8000:
        raise AIRuntimeError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Message is too long.", code="ai_message_too_long")

    settings = get_settings()
    provider_name = "openrouter"
    model_name = _resolve_model_for_agent(agent_key, settings)
    correlation_id = uuid4()

    pricing_validated, pricing_source, in_price_1m, out_price_1m, pricing_block_reason = _pricing_state_for_model(model_name, settings)
    lock_conn = None
    reservation_event: AIUsageEvent | None = None
    reservation_committed = False
    provider_called = False
    try:
        # Critical section on a dedicated physical connection so advisory lock cannot be
        # lost/stranded by SQLAlchemy session pool behavior.
        lock_conn = _acquire_budget_lock_conn()
        try:
            snapshot = _budget_snapshot(db, pricing_validated=pricing_validated, pricing_source=pricing_source)

            # No pricing validated / no model pricing / no FX => cannot safely authorize paid request. Block.
            if not pricing_validated or not pricing_source or in_price_1m is None or out_price_1m is None:
                _record_usage(
                    db,
                    user=actor,
                    conversation_id=conv.id,
                    agent_key=agent_key,
                    provider=provider_name,
                    model=model_name,
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    estimated_cost_idr=None,
                    pricing_source=pricing_source,
                    request_status="blocked_policy",
                    correlation_id=correlation_id,
                )
                record_audit_event(
                    db,
                    actor_type="user",
                    actor_user_id=actor.id,
                    action="ai.request.blocked",
                    entity_type="ai_conversation",
                    entity_id=conv.id,
                    source_channel="web",
                    correlation_id=correlation_id,
                    after={"reason": pricing_block_reason or "pricing_not_validated", "agent_key": agent_key, "model": model_name},
                )
                db.commit()
                raise AIRuntimeError(
                    status.HTTP_409_CONFLICT,
                    "AI request blocked: pricing source is not validated. Configure validated pricing before paid requests.",
                    code="ai_pricing_not_validated",
                )

            if snapshot.has_unresolved_ambiguous_cost:
                _record_usage(
                    db,
                    user=actor,
                    conversation_id=conv.id,
                    agent_key=agent_key,
                    provider=provider_name,
                    model=model_name,
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    estimated_cost_idr=None,
                    pricing_source=pricing_source,
                    request_status="blocked_policy",
                    correlation_id=correlation_id,
                )
                record_audit_event(
                    db,
                    actor_type="user",
                    actor_user_id=actor.id,
                    action="ai.request.blocked",
                    entity_type="ai_conversation",
                    entity_id=conv.id,
                    source_channel="web",
                    correlation_id=correlation_id,
                    after={"reason": "ambiguous_cost_unreconciled", "agent_key": agent_key, "model": model_name},
                )
                db.commit()
                raise AIRuntimeError(
                    status.HTTP_409_CONFLICT,
                    "AI request blocked: prior request has ambiguous provider cost and requires reconciliation.",
                    code="ai_cost_reconciliation_required",
                )

            if snapshot.spent_idr >= Decimal(snapshot.hard_cap_idr):
                _record_usage(
                    db,
                    user=actor,
                    conversation_id=conv.id,
                    agent_key=agent_key,
                    provider=provider_name,
                    model=model_name,
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    estimated_cost_idr=None,
                    pricing_source=pricing_source,
                    request_status="blocked_budget",
                    correlation_id=correlation_id,
                )
                db.commit()
                raise AIRuntimeError(
                    status.HTTP_409_CONFLICT,
                    "AI budget hard cap reached (Rp80.000). Request blocked.",
                    code="ai_budget_hard_cap",
                )

        # Build request before external call. No DB tx held across provider call.
        history = _load_history(db, conversation_id=conv.id)
        system_prompt = AGENT_SYSTEM_INSTRUCTIONS[agent_key]
        messages = [ProviderMessage(role="system", content=system_prompt)]
        if agent_key == "racha":
            messages.append(ProviderMessage(role="system", content=build_finance_context(db, actor=actor)))
        elif agent_key == "char":
            messages.append(ProviderMessage(role="system", content=build_draft_context(db, actor=actor)))
        for m in history:
            if m.role in {"user", "assistant", "system"}:
                messages.append(ProviderMessage(role=m.role, content=m.content))
        messages.append(ProviderMessage(role="user", content=clean_content))

            # Conservative max-cost preflight (before provider call). Fail closed.
            max_output_tokens = int(getattr(settings, "openrouter_max_estimated_output_tokens", 1024) or 1024)
            max_estimated_cost_idr = _estimate_max_request_cost_idr(
                messages=messages,
                max_output_tokens=max_output_tokens,
                input_idr_per_1m=in_price_1m,
                output_idr_per_1m=out_price_1m,
            )
            if (snapshot.spent_idr + max_estimated_cost_idr) > Decimal(snapshot.hard_cap_idr):
                _record_usage(
                    db,
                    user=actor,
                    conversation_id=conv.id,
                    agent_key=agent_key,
                    provider=provider_name,
                    model=model_name,
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    estimated_cost_idr=None,
                    pricing_source=pricing_source,
                    request_status="blocked_budget",
                    correlation_id=correlation_id,
                )
                record_audit_event(
                    db,
                    actor_type="user",
                    actor_user_id=actor.id,
                    action="ai.request.blocked",
                    entity_type="ai_conversation",
                    entity_id=conv.id,
                    source_channel="web",
                    correlation_id=correlation_id,
                    after={"reason": "max_estimated_cost_exceeds_hard_cap", "agent_key": agent_key, "model": model_name},
                )
                db.commit()
                raise AIRuntimeError(
                    status.HTTP_409_CONFLICT,
                    "AI budget hard cap reached (Rp80.000). Request blocked.",
                    code="ai_budget_hard_cap",
                )

            # Durable reservation BEFORE provider call (schema-compatible):
            # counted as spent (timeout) and marked ambiguous so crash/ambiguity fails closed.
            reservation_event = AIUsageEvent(
                user_id=actor.id,
                conversation_id=conv.id,
                agent_key=agent_key,
                provider=provider_name,
                model=model_name,
                input_tokens=0,
                output_tokens=0,
                total_tokens=0,
                estimated_cost_idr=max_estimated_cost_idr,
                pricing_source=AMBIGUOUS_COST_MARKER,
                request_status="timeout",
                correlation_id=correlation_id,
            )
            db.add(reservation_event)
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=actor.id,
                action="ai.request.reserved",
                entity_type="ai_conversation",
                entity_id=conv.id,
                source_channel="web",
                correlation_id=correlation_id,
                after={"agent_key": agent_key, "model": model_name, "reserved_cost_idr": str(max_estimated_cost_idr)},
            )
            db.commit()
            db.refresh(reservation_event)
            reservation_committed = True
        finally:
            _release_budget_lock_conn(lock_conn)
            lock_conn = None

        # Provider call happens only after durable reservation commit.
        provider_client = provider or OpenRouterProvider(settings=settings)
        try:
            provider_called = True
            response = provider_client.chat(
                AIChatRequest(model=model_name, messages=messages, temperature=0.2, max_tokens=max_output_tokens)
            )
        except (AIProviderTimeoutError, AIProviderRateLimitError, AIProviderAuthError, AIProviderBadResponseError, AIProviderUnavailableError, AIProviderRequestError, AIConfigError) as exc:
            ambiguous_cost = bool(getattr(exc, "ambiguous", False)) or isinstance(exc, AIProviderTimeoutError) or (
                isinstance(exc, AIProviderUnavailableError)
                and getattr(exc, "code", "") in {"ai_unavailable_ambiguous", "ai_provider_5xx_ambiguous"}
            )
            status_name = "timeout" if isinstance(exc, AIProviderTimeoutError) else "rate_limited" if isinstance(exc, AIProviderRateLimitError) else "error"
            if ambiguous_cost:
                # Keep durable reservation active (already ambiguous/counted). Record best-effort failure audit.
                try:
                    user_msg = AIMessage(
                        conversation_id=conv.id,
                        role="user",
                        content=clean_content,
                        provider=provider_name,
                        model=model_name,
                        correlation_id=correlation_id,
                    )
                    conv.updated_at = _now()
                    db.add(user_msg)
                    db.add(conv)
                    record_audit_event(
                        db,
                        actor_type="user",
                        actor_user_id=actor.id,
                        action="ai.request.failed",
                        entity_type="ai_conversation",
                        entity_id=conv.id,
                        source_channel="web",
                        correlation_id=correlation_id,
                        after={
                            "agent_key": agent_key,
                            "status": status_name,
                            "error_code": exc.code,
                            "ambiguous_cost": True,
                            "reserved_cost_idr": str(max_estimated_cost_idr),
                            "reservation_event_id": str(reservation_event.id) if reservation_event else None,
                        },
                    )
                    db.commit()
                except Exception:
                    db.rollback()
                    # Reservation row was already committed before provider call; fail closed.
                raise AIRuntimeError(
                    status.HTTP_409_CONFLICT,
                    "AI provider outcome is ambiguous. Cost was conservatively reserved and reconciliation is required before new paid requests.",
                    code="ai_cost_reconciliation_required",
                )

            # Definitive provider-side failure response (no timeout/ambiguous transport). Release reservation.
            try:
                if reservation_event is not None:
                    _finalize_usage_event_as_cancelled(db, reservation_event)
                _record_usage(
                    db,
                    user=actor,
                    conversation_id=conv.id,
                    agent_key=agent_key,
                    provider=provider_name,
                    model=model_name,
                    input_tokens=0,
                    output_tokens=0,
                    total_tokens=0,
                    estimated_cost_idr=None,
                    pricing_source=pricing_source,
                    request_status=status_name,
                    correlation_id=correlation_id,
                )
                user_msg = AIMessage(
                    conversation_id=conv.id,
                    role="user",
                    content=clean_content,
                    provider=provider_name,
                    model=model_name,
                    correlation_id=correlation_id,
                )
                conv.updated_at = _now()
                db.add(user_msg)
                db.add(conv)
                record_audit_event(
                    db,
                    actor_type="user",
                    actor_user_id=actor.id,
                    action="ai.request.failed",
                    entity_type="ai_conversation",
                    entity_id=conv.id,
                    source_channel="web",
                    correlation_id=correlation_id,
                    after={"agent_key": agent_key, "status": status_name, "error_code": exc.code, "ambiguous_cost": False},
                )
                db.commit()
            except Exception:
                db.rollback()
                # If we cannot safely release reservation, keep original ambiguous reservation active.
                raise AIRuntimeError(
                    status.HTTP_409_CONFLICT,
                    "AI request failed and reservation release could not be confirmed. Reconciliation required.",
                    code="ai_cost_reconciliation_required",
                )
            raise AIRuntimeError(status.HTTP_502_BAD_GATEWAY, exc.safe_message, code=exc.code)

        # Fail closed if provider reports a different model than the validated/priced one.
        response_model = (response.model or "").strip()
        if response_model and response_model != model_name:
            try:
                user_msg = AIMessage(conversation_id=conv.id, role="user", content=clean_content, provider=response.provider, model=response_model, correlation_id=correlation_id)
                conv.updated_at = _now()
                db.add_all([user_msg, conv])
                record_audit_event(db, actor_type="user", actor_user_id=actor.id, action="ai.request.blocked", entity_type="ai_conversation", entity_id=conv.id, source_channel="web", correlation_id=correlation_id, after={"reason": "model_mismatch_unpriced", "agent_key": agent_key, "requested_model": model_name, "actual_model": response_model, "reserved_cost_idr": str(max_estimated_cost_idr)})
                db.commit()
            except Exception:
                db.rollback()
            raise AIRuntimeError(status.HTTP_409_CONFLICT, "AI response blocked: model mismatch for validated pricing. Cost reserved for reconciliation.", code="ai_cost_reconciliation_required")

        # Unknown/unsupported cost-bearing usage components: fail closed and keep reservation.
        if response.usage.has_unknown_cost_components:
            try:
                user_msg = AIMessage(conversation_id=conv.id, role="user", content=clean_content, provider=response.provider, model=response.model, correlation_id=correlation_id)
                conv.updated_at = _now()
                db.add_all([user_msg, conv])
                record_audit_event(db, actor_type="user", actor_user_id=actor.id, action="ai.request.blocked", entity_type="ai_conversation", entity_id=conv.id, source_channel="web", correlation_id=correlation_id, after={"reason": "unsupported_usage_cost_components", "agent_key": agent_key, "model": model_name, "reserved_cost_idr": str(max_estimated_cost_idr)})
                db.commit()
            except Exception:
                db.rollback()
            raise AIRuntimeError(status.HTTP_409_CONFLICT, "AI response blocked: usage contains unsupported cost components. Cost reserved for reconciliation.", code="ai_cost_reconciliation_required")

        in_tokens = response.usage.input_tokens
        out_tokens = response.usage.output_tokens
        total_tokens = response.usage.total_tokens
        if total_tokens is None and in_tokens is not None and out_tokens is not None:
            total_tokens = in_tokens + out_tokens
        # Only calculate when pricing is validated. Never guess. Unknown tokens => cannot price safely.
        estimated_cost_idr = None
        if pricing_validated and pricing_source and in_price_1m is not None and out_price_1m is not None:
            if in_tokens is None or out_tokens is None:
                try:
                    user_msg = AIMessage(conversation_id=conv.id, role="user", content=clean_content, provider=response.provider, model=response.model, correlation_id=correlation_id)
                    conv.updated_at = _now()
                    db.add_all([user_msg, conv])
                    record_audit_event(db, actor_type="user", actor_user_id=actor.id, action="ai.request.blocked", entity_type="ai_conversation", entity_id=conv.id, source_channel="web", correlation_id=correlation_id, after={"reason": "token_usage_unknown_for_pricing", "agent_key": agent_key, "reserved_cost_idr": str(max_estimated_cost_idr)})
                    db.commit()
                except Exception:
                    db.rollback()
                raise AIRuntimeError(status.HTTP_409_CONFLICT, "AI response blocked: token usage unknown. Cost reserved for reconciliation.", code="ai_cost_reconciliation_required")

            token_cost = ((Decimal(in_tokens) * in_price_1m) + (Decimal(out_tokens) * out_price_1m)) / Decimal(1_000_000)
            token_cost = token_cost.quantize(Decimal("0.01"), rounding=ROUND_UP)

            provider_cost_idr: Decimal | None = None
            if response.usage.provider_cost_usd is not None:
                try:
                    usd = Decimal(str(response.usage.provider_cost_usd))
                except Exception:
                    usd = None
                if usd is None or usd < 0:
                    usd = None
                if usd is not None:
                    # Convert provider-reported USD cost using validated FX + buffer (conservative).
                    fx = _parse_decimal_positive(getattr(settings, "openrouter_fx_usd_idr", None))
                    raw_buffer = getattr(settings, "openrouter_pricing_safety_buffer_pct", None)
                    buffer_dec = Decimal(str(raw_buffer)) if isinstance(raw_buffer, (int, float, str, Decimal)) and not isinstance(raw_buffer, bool) else Decimal("0")
                    if fx is not None:
                        provider_cost_idr = (usd * fx * (Decimal("1") + buffer_dec)).quantize(Decimal("0.01"), rounding=ROUND_UP)

            if response.usage.provider_cost_usd is not None and provider_cost_idr is None:
                try:
                    user_msg = AIMessage(conversation_id=conv.id, role="user", content=clean_content, provider=response.provider, model=response.model, correlation_id=correlation_id)
                    conv.updated_at = _now()
                    db.add_all([user_msg, conv])
                    record_audit_event(db, actor_type="user", actor_user_id=actor.id, action="ai.request.blocked", entity_type="ai_conversation", entity_id=conv.id, source_channel="web", correlation_id=correlation_id, after={"reason": "provider_cost_unverifiable", "agent_key": agent_key, "reserved_cost_idr": str(max_estimated_cost_idr)})
                    db.commit()
                except Exception:
                    db.rollback()
                raise AIRuntimeError(status.HTTP_409_CONFLICT, "AI response blocked: provider cost could not be validated. Cost reserved for reconciliation.", code="ai_cost_reconciliation_required")

            estimated_cost_idr = token_cost if provider_cost_idr is None else max(token_cost, provider_cost_idr)
            estimated_cost_idr = estimated_cost_idr.quantize(Decimal("0.01"), rounding=ROUND_UP)

            # Provider already called; if actual cost exceeds remaining hard cap, keep reservation and block.
            if (snapshot.spent_idr - max_estimated_cost_idr + estimated_cost_idr) > Decimal(snapshot.hard_cap_idr):
                # Reservation already counted; if actual exceeds cap, keep ambiguous reservation (do not reduce).
                try:
                    user_msg = AIMessage(conversation_id=conv.id, role="user", content=clean_content, provider=response.provider, model=response.model, correlation_id=correlation_id)
                    conv.updated_at = _now()
                    db.add_all([user_msg, conv])
                    # escalate reservation to actual if larger (still ambiguous)
                    if reservation_event is not None and (reservation_event.estimated_cost_idr or Decimal("0")) < estimated_cost_idr:
                        reservation_event.estimated_cost_idr = estimated_cost_idr
                        db.add(reservation_event)
                    record_audit_event(db, actor_type="user", actor_user_id=actor.id, action="ai.request.blocked", entity_type="ai_conversation", entity_id=conv.id, source_channel="web", correlation_id=correlation_id, after={"reason": "actual_cost_exceeded_hard_cap_post_response", "agent_key": agent_key, "actual_cost_idr": str(estimated_cost_idr)})
                    db.commit()
                except Exception:
                    db.rollback()
                raise AIRuntimeError(status.HTTP_409_CONFLICT, "AI response blocked: actual cost exceeded hard cap. Cost reserved and reconciliation required.", code="ai_cost_reconciliation_required")

        # Success path: store user + assistant and finalize existing reservation row.
        user_msg = AIMessage(
            conversation_id=conv.id,
            role="user",
            content=clean_content,
            provider=response.provider,
            model=response.model,
            correlation_id=correlation_id,
        )
        db.add(user_msg)
        db.flush()  # ensure user message is ordered before assistant when timestamps tie
        assistant_msg = AIMessage(
            conversation_id=conv.id,
            role="assistant",
            content=response.output_text,
            provider=response.provider,
            model=response.model,
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
            total_tokens=response.usage.total_tokens,
            correlation_id=correlation_id,
        )
        conv.updated_at = _now()
        db.add_all([assistant_msg, conv])
        db.flush()

        if reservation_event is None:
            # Should not happen; fail closed.
            raise AIRuntimeError(status.HTTP_409_CONFLICT, "AI reservation missing; reconciliation required.", code="ai_cost_reconciliation_required")
        reservation_event.request_status = "success"
        reservation_event.provider = response.provider
        reservation_event.model = response.model
        reservation_event.input_tokens = max(0, int(in_tokens or 0))
        reservation_event.output_tokens = max(0, int(out_tokens or 0))
        reservation_event.total_tokens = max(0, int(total_tokens or 0))
        reservation_event.estimated_cost_idr = estimated_cost_idr
        reservation_event.pricing_source = pricing_source
        db.add(reservation_event)
        record_audit_event(
            db,
            actor_type="user",
            actor_user_id=actor.id,
            action="ai.request.success",
            entity_type="ai_conversation",
            entity_id=conv.id,
            source_channel="web",
            correlation_id=correlation_id,
            after={
                "agent_key": agent_key,
                "provider": response.provider,
                "model": response.model,
                "input_tokens": reservation_event.input_tokens,
                "output_tokens": reservation_event.output_tokens,
                "total_tokens": reservation_event.total_tokens,
                "estimated_cost_idr": str(estimated_cost_idr) if estimated_cost_idr is not None else None,
            },
        )
        try:
            db.commit()
        except Exception:
            # Provider already responded and reservation was already committed as ambiguous.
            # Do not claim success; leave reservation active for reconciliation.
            db.rollback()
            # DB retains previously committed ambiguous reservation row. Keep in-memory state consistent.
            try:
                reservation_event.request_status = "timeout"
                reservation_event.pricing_source = AMBIGUOUS_COST_MARKER
                reservation_event.estimated_cost_idr = max_estimated_cost_idr
            except Exception:
                pass
            raise AIRuntimeError(
                status.HTTP_409_CONFLICT,
                "AI request blocked: usage finalization failed after provider response. Reserved cost remains active for reconciliation.",
                code="ai_cost_reconciliation_required",
            )
        db.refresh(conv)
        db.refresh(user_msg)
        db.refresh(assistant_msg)
        db.refresh(reservation_event)

        snapshot_after = _budget_snapshot(db, pricing_validated=pricing_validated, pricing_source=pricing_source)
        return {
            "conversation": conv,
            "user_message": user_msg,
            "assistant_message": assistant_msg,
            "usage": {
                "input_tokens": reservation_event.input_tokens,
                "output_tokens": reservation_event.output_tokens,
                "total_tokens": reservation_event.total_tokens,
                "estimated_cost_idr": str(reservation_event.estimated_cost_idr) if reservation_event.estimated_cost_idr is not None else None,
                "pricing_source": pricing_source,
            },
            "budget": {
                "monthly_budget_idr": snapshot_after.monthly_budget_idr,
                "hard_cap_idr": snapshot_after.hard_cap_idr,
                "reserve_idr": snapshot_after.reserve_idr,
                "spent_idr": str(snapshot_after.spent_idr),
                "remaining_to_hard_cap_idr": str(snapshot_after.remaining_to_hard_cap_idr),
                "warnings": _budget_warnings(snapshot_after),
                "pricing_validated": snapshot_after.pricing_validated,
            },
            "correlation_id": str(correlation_id),
        }
    except Exception:
        # If reservation was created/committed before provider call and provider was never called,
        # release it (definitive no-cost). If provider was called or reservation ambiguous, keep it.
        if reservation_committed and not provider_called and reservation_event is not None:
            try:
                _finalize_usage_event_as_cancelled(db, reservation_event)
                record_audit_event(
                    db,
                    actor_type="user",
                    actor_user_id=actor.id,
                    action="ai.request.cancelled",
                    entity_type="ai_conversation",
                    entity_id=conv.id,
                    source_channel="web",
                    correlation_id=correlation_id,
                    after={"reason": "pre_provider_failure", "reservation_event_id": str(reservation_event.id)},
                )
                db.commit()
            except Exception:
                db.rollback()
                # Keep reservation rather than risking uncancelled ambiguous state.
        raise
    finally:
        if lock_conn is not None:
            _release_budget_lock_conn(lock_conn)
