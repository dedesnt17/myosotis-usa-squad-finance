from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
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


def _budget_snapshot(db: Session, *, pricing_validated: bool, pricing_source: str | None) -> BudgetSnapshot:
    month_start = _now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    spent = db.execute(
        select(func.coalesce(func.sum(AIUsageEvent.estimated_cost_idr), 0)).where(
            AIUsageEvent.created_at >= month_start,
            AIUsageEvent.request_status == "success",
            AIUsageEvent.estimated_cost_idr.is_not(None),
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
    )


def _budget_warnings(snapshot: BudgetSnapshot) -> list[str]:
    warnings: list[str] = []
    if snapshot.spent_idr >= Decimal(snapshot.warning_2_idr):
        warnings.append("warning_70000")
    elif snapshot.spent_idr >= Decimal(snapshot.warning_1_idr):
        warnings.append("warning_50000")
    return warnings


def _pricing_state() -> tuple[bool, str | None, Decimal | None, Decimal | None]:
    # No guessed pricing/FX. Until validated pricing config is provided, paid calls are blocked.
    settings = get_settings()
    validated = bool(getattr(settings, "openrouter_pricing_validated", False))
    source = getattr(settings, "openrouter_pricing_source", None)
    source_clean = source.strip() if isinstance(source, str) and source.strip() else None
    in_price = getattr(settings, "openrouter_price_input_idr_per_1m", None)
    out_price = getattr(settings, "openrouter_price_output_idr_per_1m", None)
    in_dec = Decimal(str(in_price)) if isinstance(in_price, (int, float)) and in_price >= 0 else None
    out_dec = Decimal(str(out_price)) if isinstance(out_price, (int, float)) and out_price >= 0 else None
    return validated, source_clean, in_dec, out_dec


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


def _acquire_budget_lock(db: Session) -> None:
    db.execute(text("SELECT pg_advisory_lock(:k)"), {"k": BUDGET_LOCK_KEY})
    db.commit()


def _release_budget_lock(db: Session) -> None:
    try:
        db.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": BUDGET_LOCK_KEY})
        db.commit()
    except Exception:
        db.rollback()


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
    model_name = settings.openrouter_model.strip() or "(unconfigured)"
    correlation_id = uuid4()

    pricing_validated, pricing_source, in_price_1m, out_price_1m = _pricing_state()
    _acquire_budget_lock(db)
    try:
        # Budget check under global lock.
        snapshot = _budget_snapshot(db, pricing_validated=pricing_validated, pricing_source=pricing_source)

        # No pricing validated => cannot safely authorize paid request. Block.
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
                after={"reason": "pricing_not_validated", "agent_key": agent_key},
            )
            db.commit()
            raise AIRuntimeError(
                status.HTTP_409_CONFLICT,
                "AI request blocked: pricing source is not validated. Configure validated pricing before paid requests.",
                code="ai_pricing_not_validated",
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

        provider_client = provider or OpenRouterProvider(settings=settings)
        try:
            response = provider_client.chat(AIChatRequest(model=model_name, messages=messages, temperature=0.2))
        except (AIProviderTimeoutError, AIProviderRateLimitError, AIProviderAuthError, AIProviderBadResponseError, AIProviderUnavailableError, AIProviderRequestError, AIConfigError) as exc:
            status_name = "timeout" if isinstance(exc, AIProviderTimeoutError) else "rate_limited" if isinstance(exc, AIProviderRateLimitError) else "error"
            # Persist user message + failed usage event (no assistant message) in a fresh tx.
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
            record_audit_event(
                db,
                actor_type="user",
                actor_user_id=actor.id,
                action="ai.request.failed",
                entity_type="ai_conversation",
                entity_id=conv.id,
                source_channel="web",
                correlation_id=correlation_id,
                after={"agent_key": agent_key, "status": status_name, "error_code": exc.code},
            )
            db.commit()
            raise AIRuntimeError(status.HTTP_502_BAD_GATEWAY, exc.safe_message, code=exc.code)

        in_tokens = response.usage.input_tokens
        out_tokens = response.usage.output_tokens
        total_tokens = response.usage.total_tokens
        if total_tokens is None and in_tokens is not None and out_tokens is not None:
            total_tokens = in_tokens + out_tokens
        # Only calculate when pricing is validated. Never guess. Unknown tokens => cannot price safely.
        estimated_cost_idr = None
        if pricing_validated and pricing_source and in_price_1m is not None and out_price_1m is not None:
            if in_tokens is None or out_tokens is None:
                # Cannot safely compute cost; do not treat unknown as zero.
                user_msg = AIMessage(conversation_id=conv.id, role="user", content=clean_content, provider=response.provider, model=response.model, correlation_id=correlation_id)
                conv.updated_at = _now()
                db.add_all([user_msg, conv])
                _record_usage(
                    db, user=actor, conversation_id=conv.id, agent_key=agent_key,
                    provider=response.provider, model=response.model,
                    input_tokens=0, output_tokens=0, total_tokens=0,
                    estimated_cost_idr=None, pricing_source=pricing_source,
                    request_status="blocked_policy", correlation_id=correlation_id,
                )
                record_audit_event(db, actor_type="user", actor_user_id=actor.id, action="ai.request.blocked", entity_type="ai_conversation", entity_id=conv.id, source_channel="web", correlation_id=correlation_id, after={"reason": "token_usage_unknown_for_pricing", "agent_key": agent_key})
                db.commit()
                raise AIRuntimeError(status.HTTP_409_CONFLICT, "AI response blocked: token usage unknown, cannot calculate validated cost.", code="ai_usage_unknown")
            estimated_cost_idr = ((Decimal(in_tokens) * in_price_1m) + (Decimal(out_tokens) * out_price_1m)) / Decimal(1_000_000)
            estimated_cost_idr = estimated_cost_idr.quantize(Decimal("0.01"))

        # Success path: store user + assistant + usage in one tx.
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

        usage_event = _record_usage(
            db,
            user=actor,
            conversation_id=conv.id,
            agent_key=agent_key,
            provider=response.provider,
            model=response.model,
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            total_tokens=total_tokens,
            estimated_cost_idr=estimated_cost_idr,
            pricing_source=pricing_source,
            request_status="success",
            correlation_id=correlation_id,
        )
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
                "input_tokens": usage_event.input_tokens,
                "output_tokens": usage_event.output_tokens,
                "total_tokens": usage_event.total_tokens,
                "estimated_cost_idr": None,
            },
        )
        db.commit()
        db.refresh(conv)
        db.refresh(user_msg)
        db.refresh(assistant_msg)
        db.refresh(usage_event)

        snapshot_after = _budget_snapshot(db, pricing_validated=pricing_validated, pricing_source=pricing_source)
        return {
            "conversation": conv,
            "user_message": user_msg,
            "assistant_message": assistant_msg,
            "usage": {
                "input_tokens": usage_event.input_tokens,
                "output_tokens": usage_event.output_tokens,
                "total_tokens": usage_event.total_tokens,
                "estimated_cost_idr": str(usage_event.estimated_cost_idr) if usage_event.estimated_cost_idr is not None else None,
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
    finally:
        _release_budget_lock(db)
