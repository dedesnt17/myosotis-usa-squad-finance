"""Phase F1-B: AI conversation/message/usage foundation (no runtime).

Revision ID: 0004_phaseF_ai_db_foundation
Revises: 0003_phaseD2_coa_hardening
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_phaseF_ai_db_foundation"
down_revision: str | Sequence[str] | None = "0003_phaseD2_coa_hardening"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

AGENT_KEYS = ("ran", "char", "racha")
CONVERSATION_STATUSES = ("active", "archived", "closed")
MESSAGE_ROLES = ("system", "user", "assistant")
USAGE_STATUSES = ("success", "error", "timeout", "rate_limited", "blocked_budget", "blocked_policy", "cancelled")


def upgrade() -> None:
    op.create_table(
        "ai_conversations",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("agent_key", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("agent_key IN ('ran','char','racha')", name="ck_ai_conversations_agent_key_valid"),
        sa.CheckConstraint("status IN ('active','archived','closed')", name="ck_ai_conversations_status_valid"),
        sa.CheckConstraint("title IS NULL OR char_length(trim(title)) > 0", name="ck_ai_conversations_title_not_blank"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_ai_conversations_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_conversations")),
    )
    op.create_index("ix_ai_conversations_user_created", "ai_conversations", ["user_id", "created_at"], unique=False)
    op.create_index("ix_ai_conversations_user_agent_created", "ai_conversations", ["user_id", "agent_key", "created_at"], unique=False)

    op.create_table(
        "ai_messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=True),
        sa.Column("model", sa.String(length=160), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("correlation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("role IN ('system','user','assistant')", name="ck_ai_messages_role_valid"),
        sa.CheckConstraint("char_length(trim(content)) > 0", name="ck_ai_messages_content_not_blank"),
        sa.CheckConstraint("input_tokens IS NULL OR input_tokens >= 0", name="ck_ai_messages_input_tokens_nonneg"),
        sa.CheckConstraint("output_tokens IS NULL OR output_tokens >= 0", name="ck_ai_messages_output_tokens_nonneg"),
        sa.CheckConstraint("total_tokens IS NULL OR total_tokens >= 0", name="ck_ai_messages_total_tokens_nonneg"),
        sa.ForeignKeyConstraint(["conversation_id"], ["ai_conversations.id"], ondelete="RESTRICT", name=op.f("fk_ai_messages_conversation_id_ai_conversations")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_messages")),
    )
    op.create_index("ix_ai_messages_conversation_created", "ai_messages", ["conversation_id", "created_at"], unique=False)
    op.create_index("ix_ai_messages_correlation_id", "ai_messages", ["correlation_id"], unique=False)

    op.create_table(
        "ai_usage_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("agent_key", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=160), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("estimated_cost_idr", sa.Numeric(precision=18, scale=2), nullable=True),
        sa.Column("pricing_source", sa.String(length=160), nullable=True),
        sa.Column("request_status", sa.String(length=32), nullable=False),
        sa.Column("correlation_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("agent_key IN ('ran','char','racha')", name="ck_ai_usage_events_agent_key_valid"),
        sa.CheckConstraint("request_status IN ('success','error','timeout','rate_limited','blocked_budget','blocked_policy','cancelled')", name="ck_ai_usage_events_status_valid"),
        sa.CheckConstraint("input_tokens >= 0", name="ck_ai_usage_events_input_tokens_nonneg"),
        sa.CheckConstraint("output_tokens >= 0", name="ck_ai_usage_events_output_tokens_nonneg"),
        sa.CheckConstraint("total_tokens >= 0", name="ck_ai_usage_events_total_tokens_nonneg"),
        sa.CheckConstraint("estimated_cost_idr IS NULL OR estimated_cost_idr >= 0", name="ck_ai_usage_events_cost_nonneg"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_ai_usage_events_user_id_users")),
        sa.ForeignKeyConstraint(["conversation_id"], ["ai_conversations.id"], ondelete="RESTRICT", name=op.f("fk_ai_usage_events_conversation_id_ai_conversations")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_usage_events")),
    )
    op.create_index("ix_ai_usage_events_user_created", "ai_usage_events", ["user_id", "created_at"], unique=False)
    op.create_index("ix_ai_usage_events_conversation_created", "ai_usage_events", ["conversation_id", "created_at"], unique=False)
    op.create_index("ix_ai_usage_events_agent_created", "ai_usage_events", ["agent_key", "created_at"], unique=False)
    op.create_index("ix_ai_usage_events_correlation_id", "ai_usage_events", ["correlation_id"], unique=False)

    # Usage events are append-only (same protection pattern as audit_logs).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_ai_usage_event_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'ai_usage_events is append-only; % is not allowed', TG_OP;
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_ai_usage_events_no_update
        BEFORE UPDATE ON ai_usage_events
        FOR EACH ROW EXECUTE FUNCTION prevent_ai_usage_event_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_ai_usage_events_no_delete
        BEFORE DELETE ON ai_usage_events
        FOR EACH ROW EXECUTE FUNCTION prevent_ai_usage_event_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_ai_usage_events_no_delete ON ai_usage_events;")
    op.execute("DROP TRIGGER IF EXISTS trg_ai_usage_events_no_update ON ai_usage_events;")
    op.execute("DROP FUNCTION IF EXISTS prevent_ai_usage_event_mutation();")

    op.drop_index("ix_ai_usage_events_correlation_id", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_events_agent_created", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_events_conversation_created", table_name="ai_usage_events")
    op.drop_index("ix_ai_usage_events_user_created", table_name="ai_usage_events")
    op.drop_table("ai_usage_events")

    op.drop_index("ix_ai_messages_correlation_id", table_name="ai_messages")
    op.drop_index("ix_ai_messages_conversation_created", table_name="ai_messages")
    op.drop_table("ai_messages")

    op.drop_index("ix_ai_conversations_user_agent_created", table_name="ai_conversations")
    op.drop_index("ix_ai_conversations_user_created", table_name="ai_conversations")
    op.drop_table("ai_conversations")
