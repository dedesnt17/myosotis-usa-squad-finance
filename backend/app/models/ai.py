"""Phase F AI foundation models (conversations, messages, usage events).

F1-B scope: persistence foundation only. No runtime/provider execution logic.
"""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AIConversation(Base):
    __tablename__ = "ai_conversations"
    __table_args__ = (
        CheckConstraint("agent_key IN ('ran','char','racha')", name="ck_ai_conversations_agent_key_valid"),
        CheckConstraint("status IN ('active','archived','closed')", name="ck_ai_conversations_status_valid"),
        CheckConstraint("title IS NULL OR char_length(trim(title)) > 0", name="ck_ai_conversations_title_not_blank"),
        Index("ix_ai_conversations_user_created", "user_id", "created_at"),
        Index("ix_ai_conversations_user_agent_created", "user_id", "agent_key", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    agent_key: Mapped[str] = mapped_column(String(20), nullable=False)
    title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


class AIMessage(Base):
    __tablename__ = "ai_messages"
    __table_args__ = (
        CheckConstraint("role IN ('system','user','assistant')", name="ck_ai_messages_role_valid"),
        CheckConstraint("char_length(trim(content)) > 0", name="ck_ai_messages_content_not_blank"),
        CheckConstraint("input_tokens IS NULL OR input_tokens >= 0", name="ck_ai_messages_input_tokens_nonneg"),
        CheckConstraint("output_tokens IS NULL OR output_tokens >= 0", name="ck_ai_messages_output_tokens_nonneg"),
        CheckConstraint("total_tokens IS NULL OR total_tokens >= 0", name="ck_ai_messages_total_tokens_nonneg"),
        Index("ix_ai_messages_conversation_created", "conversation_id", "created_at"),
        Index("ix_ai_messages_correlation_id", "correlation_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    conversation_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("ai_conversations.id", ondelete="RESTRICT"), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str | None] = mapped_column(String(64), nullable=True)
    model: Mapped[str | None] = mapped_column(String(160), nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    correlation_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))


class AIUsageEvent(Base):
    __tablename__ = "ai_usage_events"
    __table_args__ = (
        CheckConstraint("agent_key IN ('ran','char','racha')", name="ck_ai_usage_events_agent_key_valid"),
        CheckConstraint("request_status IN ('success','error','timeout','rate_limited','blocked_budget','blocked_policy','cancelled')", name="ck_ai_usage_events_status_valid"),
        CheckConstraint("input_tokens >= 0", name="ck_ai_usage_events_input_tokens_nonneg"),
        CheckConstraint("output_tokens >= 0", name="ck_ai_usage_events_output_tokens_nonneg"),
        CheckConstraint("total_tokens >= 0", name="ck_ai_usage_events_total_tokens_nonneg"),
        CheckConstraint("estimated_cost_idr IS NULL OR estimated_cost_idr >= 0", name="ck_ai_usage_events_cost_nonneg"),
        Index("ix_ai_usage_events_user_created", "user_id", "created_at"),
        Index("ix_ai_usage_events_conversation_created", "conversation_id", "created_at"),
        Index("ix_ai_usage_events_agent_created", "agent_key", "created_at"),
        Index("ix_ai_usage_events_correlation_id", "correlation_id"),
    )

    id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    conversation_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), ForeignKey("ai_conversations.id", ondelete="RESTRICT"), nullable=True)
    agent_key: Mapped[str] = mapped_column(String(20), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    model: Mapped[str] = mapped_column(String(160), nullable=False)
    input_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    output_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    estimated_cost_idr: Mapped[Decimal | None] = mapped_column(Numeric(18, 2), nullable=True)
    pricing_source: Mapped[str | None] = mapped_column(String(160), nullable=True)
    request_status: Mapped[str] = mapped_column(String(32), nullable=False)
    correlation_id: Mapped[UUID] = mapped_column(PG_UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=text("now()"))
