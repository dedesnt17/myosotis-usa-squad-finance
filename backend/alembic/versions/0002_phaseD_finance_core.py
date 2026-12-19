"""Phase D: finance core (COA, transactions, approvals, immutable double-entry journals).

Revision ID: 0002_phaseD_finance_core
Revises: 0001_phase1_identity_audit
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_phaseD_finance_core"
down_revision: str | Sequence[str] | None = "0001_phase1_identity_audit"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chart_of_accounts",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("account_type", sa.String(length=20), nullable=False),
        sa.Column("normal_balance", sa.String(length=10), nullable=False),
        sa.Column("parent_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_postable", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("TRUE"), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("account_type IN ('asset', 'liability', 'equity', 'income', 'expense')", name="ck_chart_of_accounts_account_type_valid"),
        sa.CheckConstraint("normal_balance IN ('debit', 'credit')", name="ck_chart_of_accounts_normal_balance_valid"),
        sa.CheckConstraint(
            "(account_type IN ('asset', 'expense') AND normal_balance = 'debit') "
            "OR (account_type IN ('liability', 'equity', 'income') AND normal_balance = 'credit')",
            name="ck_chart_of_accounts_normal_balance_matches_type",
        ),
        sa.CheckConstraint("char_length(trim(code)) > 0", name="ck_chart_of_accounts_code_not_blank"),
        sa.CheckConstraint("char_length(trim(name)) > 0", name="ck_chart_of_accounts_name_not_blank"),
        sa.ForeignKeyConstraint(["parent_id"], ["chart_of_accounts.id"], ondelete="RESTRICT", name=op.f("fk_chart_of_accounts_parent_id_chart_of_accounts")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_chart_of_accounts")),
        sa.UniqueConstraint("code", name=op.f("uq_chart_of_accounts_code")),
    )
    op.create_index("ix_chart_of_accounts_type_active", "chart_of_accounts", ["account_type", "is_active"], unique=False)
    op.create_index("ix_chart_of_accounts_parent_id", "chart_of_accounts", ["parent_id"], unique=False)

    op.create_table(
        "financial_transactions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("reference_no", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("transaction_date", sa.Date(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("transaction_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), server_default=sa.text("'draft'"), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'IDR'"), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=True),
        sa.Column("counterparty", sa.String(length=160), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("source_account_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("destination_account_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("submitted_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("approved_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("posted_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rejected_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("cancelled_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("cancel_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("transaction_type IN ('income', 'expense', 'transfer', 'opening_balance', 'adjustment')", name="ck_financial_transactions_transaction_type_valid"),
        sa.CheckConstraint("status IN ('draft', 'pending_approval', 'approved', 'posted', 'rejected', 'cancelled')", name="ck_financial_transactions_status_valid"),
        sa.CheckConstraint("amount > 0", name="ck_financial_transactions_amount_positive"),
        sa.CheckConstraint("currency = 'IDR'", name="ck_financial_transactions_currency_idr_only"),
        sa.CheckConstraint("source_account_id IS NULL OR destination_account_id IS NULL OR source_account_id <> destination_account_id", name="ck_financial_transactions_source_destination_distinct"),
        sa.CheckConstraint(
            "(transaction_type = 'income' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'expense' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'transfer' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'opening_balance' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'adjustment' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL)",
            name="ck_financial_transactions_accounts_required_for_type",
        ),
        sa.CheckConstraint("(status <> 'pending_approval' OR submitted_at IS NOT NULL)", name="ck_financial_transactions_submitted_at_required_when_pending"),
        sa.CheckConstraint("(status <> 'approved' OR approved_at IS NOT NULL)", name="ck_financial_transactions_approved_at_required_when_approved"),
        sa.CheckConstraint("(status <> 'posted' OR (posted_at IS NOT NULL AND approved_by_user_id IS NOT NULL))", name="ck_financial_transactions_posted_requires_approval"),
        sa.CheckConstraint("(status <> 'rejected' OR rejected_at IS NOT NULL)", name="ck_financial_transactions_rejected_at_required_when_rejected"),
        sa.CheckConstraint("(status <> 'cancelled' OR cancelled_at IS NOT NULL)", name="ck_financial_transactions_cancelled_at_required_when_cancelled"),
        sa.ForeignKeyConstraint(["source_account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_source_account_id_chart_of_accounts")),
        sa.ForeignKeyConstraint(["destination_account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_destination_account_id_chart_of_accounts")),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_created_by_user_id_users")),
        sa.ForeignKeyConstraint(["submitted_by_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_submitted_by_user_id_users")),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_approved_by_user_id_users")),
        sa.ForeignKeyConstraint(["posted_by_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_posted_by_user_id_users")),
        sa.ForeignKeyConstraint(["rejected_by_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_rejected_by_user_id_users")),
        sa.ForeignKeyConstraint(["cancelled_by_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_financial_transactions_cancelled_by_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_transactions")),
        sa.UniqueConstraint("reference_no", name="uq_financial_transactions_reference_no"),
        sa.UniqueConstraint("idempotency_key", name="uq_financial_transactions_idempotency_key"),
    )
    op.create_index("ix_financial_transactions_status_created", "financial_transactions", ["status", sa.text("created_at DESC")], unique=False)
    op.create_index("ix_financial_transactions_tx_date", "financial_transactions", ["transaction_date"], unique=False)
    op.create_index("ix_financial_transactions_created_by", "financial_transactions", ["created_by_user_id"], unique=False)
    op.create_index("ix_financial_transactions_source_account", "financial_transactions", ["source_account_id"], unique=False)
    op.create_index("ix_financial_transactions_destination_account", "financial_transactions", ["destination_account_id"], unique=False)

    op.create_table(
        "transaction_approvals",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("transaction_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(length=32), nullable=False),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("correlation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("metadata_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("action IN ('submitted', 'approved', 'rejected', 'cancelled', 'posted', 'reversed')", name="ck_transaction_approvals_action_valid"),
        sa.ForeignKeyConstraint(["transaction_id"], ["financial_transactions.id"], ondelete="RESTRICT", name=op.f("fk_transaction_approvals_transaction_id_financial_transactions")),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_transaction_approvals_actor_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_transaction_approvals")),
    )
    op.create_index("ix_transaction_approvals_tx_created", "transaction_approvals", ["transaction_id", sa.text("created_at DESC")], unique=False)
    op.create_index("ix_transaction_approvals_actor", "transaction_approvals", ["actor_user_id"], unique=False)

    op.create_table(
        "journal_entries",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("entry_no", sa.String(length=64), nullable=False),
        sa.Column("transaction_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reversal_of_journal_entry_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), server_default=sa.text("'posted'"), nullable=False),
        sa.Column("posted_by_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("source_type", sa.String(length=40), server_default=sa.text("'financial_transaction'"), nullable=False),
        sa.Column("correlation_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status = 'posted'", name="ck_journal_entries_status_posted_only"),
        sa.CheckConstraint("char_length(trim(description)) > 0", name="ck_journal_entries_description_not_blank"),
        sa.ForeignKeyConstraint(["transaction_id"], ["financial_transactions.id"], ondelete="RESTRICT", name=op.f("fk_journal_entries_transaction_id_financial_transactions")),
        sa.ForeignKeyConstraint(["reversal_of_journal_entry_id"], ["journal_entries.id"], ondelete="RESTRICT", name=op.f("fk_journal_entries_reversal_of_journal_entry_id_journal_entries")),
        sa.ForeignKeyConstraint(["posted_by_user_id"], ["users.id"], ondelete="RESTRICT", name=op.f("fk_journal_entries_posted_by_user_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journal_entries")),
        sa.UniqueConstraint("entry_no", name="uq_journal_entries_entry_no"),
        sa.UniqueConstraint("transaction_id", name="uq_journal_entries_transaction_id"),
    )
    op.create_index("ix_journal_entries_entry_date", "journal_entries", ["entry_date"], unique=False)
    op.create_index("ix_journal_entries_posted_at", "journal_entries", [sa.text("posted_at DESC")], unique=False)

    op.create_table(
        "journal_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("journal_entry_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("line_no", sa.Integer(), nullable=False),
        sa.Column("debit_amount", sa.Numeric(precision=18, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("credit_amount", sa.Numeric(precision=18, scale=2), server_default=sa.text("0"), nullable=False),
        sa.Column("memo", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("debit_amount >= 0", name="ck_journal_lines_debit_non_negative"),
        sa.CheckConstraint("credit_amount >= 0", name="ck_journal_lines_credit_non_negative"),
        sa.CheckConstraint("((debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0))", name="ck_journal_lines_one_sided_amount"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="RESTRICT", name=op.f("fk_journal_lines_journal_entry_id_journal_entries")),
        sa.ForeignKeyConstraint(["account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT", name=op.f("fk_journal_lines_account_id_chart_of_accounts")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_journal_lines")),
        sa.UniqueConstraint("journal_entry_id", "line_no", name="uq_journal_lines_entry_line_no"),
    )
    op.create_index("ix_journal_lines_entry_id", "journal_lines", ["journal_entry_id"], unique=False)
    op.create_index("ix_journal_lines_account_id", "journal_lines", ["account_id"], unique=False)

    # --- Immutability / integrity triggers ---
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_journal_entries_immutable()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'journal_entries is immutable (posted journals cannot be updated or deleted)'
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_journal_entries_immutable
        BEFORE UPDATE OR DELETE ON journal_entries
        FOR EACH ROW
        EXECUTE FUNCTION fn_journal_entries_immutable();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_journal_lines_immutable()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'journal_lines is immutable (posted journal lines cannot be updated or deleted)'
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_journal_lines_immutable
        BEFORE UPDATE OR DELETE ON journal_lines
        FOR EACH ROW
        EXECUTE FUNCTION fn_journal_lines_immutable();
        """
    )

    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_transaction_approvals_append_only()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'transaction_approvals is append-only (cannot be updated or deleted)'
                USING ERRCODE = '55000';
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_transaction_approvals_append_only
        BEFORE UPDATE OR DELETE ON transaction_approvals
        FOR EACH ROW
        EXECUTE FUNCTION fn_transaction_approvals_append_only();
        """
    )

    # Balanced journal enforcement (deferred so header+lines can be inserted in one tx).
    op.execute(
        """
        CREATE OR REPLACE FUNCTION fn_journal_entries_require_balanced_lines()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        DECLARE
            v_debit NUMERIC(18,2);
            v_credit NUMERIC(18,2);
            v_count INTEGER;
        BEGIN
            SELECT COUNT(*), COALESCE(SUM(debit_amount), 0), COALESCE(SUM(credit_amount), 0)
              INTO v_count, v_debit, v_credit
              FROM journal_lines
             WHERE journal_entry_id = NEW.id;

            IF v_count < 2 THEN
                RAISE EXCEPTION 'journal entry % must have at least 2 lines', NEW.id
                    USING ERRCODE = '23514';
            END IF;
            IF v_debit <> v_credit THEN
                RAISE EXCEPTION 'journal entry % is not balanced (debit %, credit %)', NEW.id, v_debit, v_credit
                    USING ERRCODE = '23514';
            END IF;
            IF v_debit <= 0 THEN
                RAISE EXCEPTION 'journal entry % must have positive total amount', NEW.id
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END;
        $$;
        """
    )
    op.execute(
        """
        CREATE CONSTRAINT TRIGGER trg_journal_entries_balanced
        AFTER INSERT ON journal_entries
        DEFERRABLE INITIALLY DEFERRED
        FOR EACH ROW
        EXECUTE FUNCTION fn_journal_entries_require_balanced_lines();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_journal_entries_balanced ON journal_entries;")
    op.execute("DROP FUNCTION IF EXISTS fn_journal_entries_require_balanced_lines();")

    op.execute("DROP TRIGGER IF EXISTS trg_transaction_approvals_append_only ON transaction_approvals;")
    op.execute("DROP FUNCTION IF EXISTS fn_transaction_approvals_append_only();")
    op.execute("DROP TRIGGER IF EXISTS trg_journal_lines_immutable ON journal_lines;")
    op.execute("DROP FUNCTION IF EXISTS fn_journal_lines_immutable();")
    op.execute("DROP TRIGGER IF EXISTS trg_journal_entries_immutable ON journal_entries;")
    op.execute("DROP FUNCTION IF EXISTS fn_journal_entries_immutable();")

    op.drop_index("ix_journal_lines_account_id", table_name="journal_lines")
    op.drop_index("ix_journal_lines_entry_id", table_name="journal_lines")
    op.drop_table("journal_lines")

    op.drop_index("ix_journal_entries_posted_at", table_name="journal_entries")
    op.drop_index("ix_journal_entries_entry_date", table_name="journal_entries")
    op.drop_table("journal_entries")

    op.drop_index("ix_transaction_approvals_actor", table_name="transaction_approvals")
    op.drop_index("ix_transaction_approvals_tx_created", table_name="transaction_approvals")
    op.drop_table("transaction_approvals")

    op.drop_index("ix_financial_transactions_destination_account", table_name="financial_transactions")
    op.drop_index("ix_financial_transactions_source_account", table_name="financial_transactions")
    op.drop_index("ix_financial_transactions_created_by", table_name="financial_transactions")
    op.drop_index("ix_financial_transactions_tx_date", table_name="financial_transactions")
    op.drop_index("ix_financial_transactions_status_created", table_name="financial_transactions")
    op.drop_table("financial_transactions")

    op.drop_index("ix_chart_of_accounts_parent_id", table_name="chart_of_accounts")
    op.drop_index("ix_chart_of_accounts_type_active", table_name="chart_of_accounts")
    op.drop_table("chart_of_accounts")
