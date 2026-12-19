"""Phase D finance core models.

Covers chart of accounts, financial transactions, approvals, and immutable
double-entry journal (header + lines). Balances are derived from posted
journal lines only (service-layer query), not stored as mutable truth.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base

MONEY_NUMERIC = Numeric(18, 2)
ZERO_MONEY = Decimal("0.00")


class ChartOfAccount(Base):
    """Chart of Accounts (COA) master data.

    No operational financial data is seeded by migrations; rows are created only
    through authorized application/service actions or explicit test fixtures.
    """

    __tablename__ = "chart_of_accounts"
    __table_args__ = (
        CheckConstraint(
            "account_type IN ('asset', 'liability', 'equity', 'income', 'expense')",
            name="account_type_valid",
        ),
        CheckConstraint(
            "normal_balance IN ('debit', 'credit')",
            name="normal_balance_valid",
        ),
        CheckConstraint(
            "(account_type IN ('asset', 'expense') AND normal_balance = 'debit') "
            "OR (account_type IN ('liability', 'equity', 'income') AND normal_balance = 'credit')",
            name="normal_balance_matches_type",
        ),
        CheckConstraint("char_length(trim(code)) > 0", name="code_not_blank"),
        CheckConstraint("char_length(trim(name)) > 0", name="name_not_blank"),
        Index("ix_chart_of_accounts_type_active", "account_type", "is_active"),
        Index("ix_chart_of_accounts_parent_id", "parent_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    normal_balance: Mapped[str] = mapped_column(String(10), nullable=False)
    account_subtype: Mapped[str | None] = mapped_column(String(40), nullable=True)
    cashflow_category: Mapped[str | None] = mapped_column(String(20), nullable=True)
    parent_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    is_postable: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("TRUE"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("TRUE"))
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class FinancialTransaction(Base):
    """Business transaction header / lifecycle record.

    Draft/pending/approved records do NOT affect balances. Only a successfully
    posted transaction (with immutable balanced journal) affects balances.
    """

    __tablename__ = "financial_transactions"
    __table_args__ = (
        CheckConstraint(
            "transaction_type IN ('income', 'expense', 'transfer', 'opening_balance', 'adjustment')",
            name="transaction_type_valid",
        ),
        CheckConstraint(
            "status IN ('draft', 'pending_approval', 'approved', 'posted', 'rejected', 'cancelled')",
            name="status_valid",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("currency = 'IDR'", name="currency_idr_only"),
        CheckConstraint(
            "source_account_id IS NULL OR destination_account_id IS NULL OR source_account_id <> destination_account_id",
            name="source_destination_distinct",
        ),
        # Type-specific account presence rules.
        CheckConstraint(
            "(transaction_type = 'income' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'expense' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'transfer' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'opening_balance' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL) "
            "OR (transaction_type = 'adjustment' AND source_account_id IS NOT NULL AND destination_account_id IS NOT NULL)",
            name="accounts_required_for_type",
        ),
        CheckConstraint(
            "(status <> 'pending_approval' OR submitted_at IS NOT NULL) ",
            name="submitted_at_required_when_pending",
        ),
        CheckConstraint(
            "(status <> 'approved' OR approved_at IS NOT NULL)",
            name="approved_at_required_when_approved",
        ),
        CheckConstraint(
            "(status <> 'posted' OR (posted_at IS NOT NULL AND approved_by_user_id IS NOT NULL))",
            name="posted_requires_approval",
        ),
        CheckConstraint(
            "(status <> 'rejected' OR rejected_at IS NOT NULL)",
            name="rejected_at_required_when_rejected",
        ),
        CheckConstraint(
            "(status <> 'cancelled' OR cancelled_at IS NOT NULL)",
            name="cancelled_at_required_when_cancelled",
        ),
        UniqueConstraint("reference_no", name="uq_financial_transactions_reference_no"),
        UniqueConstraint("idempotency_key", name="uq_financial_transactions_idempotency_key"),
        Index("ix_financial_transactions_status_created", "status", text("created_at DESC")),
        Index("ix_financial_transactions_tx_date", "transaction_date"),
        Index("ix_financial_transactions_created_by", "created_by_user_id"),
        Index("ix_financial_transactions_source_account", "source_account_id"),
        Index("ix_financial_transactions_destination_account", "destination_account_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    reference_no: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    transaction_date: Mapped[date] = mapped_column(Date, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    transaction_type: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, server_default=text("'draft'"))
    amount: Mapped[Decimal] = mapped_column(MONEY_NUMERIC, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'IDR'"))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    counterparty: Mapped[str | None] = mapped_column(String(160), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    source_account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    destination_account_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"),
        nullable=True,
    )

    created_by_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    submitted_by_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    posted_by_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    rejected_by_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    cancelled_by_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )

    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class TransactionApproval(Base):
    """Append-only approval/action history for a financial transaction."""

    __tablename__ = "transaction_approvals"
    __table_args__ = (
        CheckConstraint(
            "action IN ('submitted', 'approved', 'rejected', 'cancelled', 'posted', 'reversed')",
            name="action_valid",
        ),
        Index("ix_transaction_approvals_tx_created", "transaction_id", text("created_at DESC")),
        Index("ix_transaction_approvals_actor", "actor_user_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    transaction_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("financial_transactions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_user_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    correlation_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    metadata_json: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class JournalEntry(Base):
    """Immutable posted journal header.

    Posted journals are never updated/deleted; corrections use a new reversal
    journal entry.
    """

    __tablename__ = "journal_entries"
    __table_args__ = (
        CheckConstraint("status = 'posted'", name="status_posted_only"),
        CheckConstraint("char_length(trim(description)) > 0", name="description_not_blank"),
        UniqueConstraint("entry_no", name="uq_journal_entries_entry_no"),
        UniqueConstraint("transaction_id", name="uq_journal_entries_transaction_id"),
        Index("ix_journal_entries_entry_date", "entry_date"),
        Index("ix_journal_entries_posted_at", text("posted_at DESC")),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    entry_no: Mapped[str] = mapped_column(String(64), nullable=False)
    transaction_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("financial_transactions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    reversal_of_journal_entry_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("journal_entries.id", ondelete="RESTRICT"),
        nullable=True,
    )
    entry_date: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'posted'"))
    posted_by_user_id: Mapped[UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )
    posted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    source_type: Mapped[str] = mapped_column(String(40), nullable=False, server_default=text("'financial_transaction'"))
    correlation_id: Mapped[UUID | None] = mapped_column(PG_UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class JournalLine(Base):
    """Immutable journal line.

    Exactly one side (debit or credit) must be positive. Balance (sum debit ==
    sum credit per entry) is enforced by DB trigger and by service validation.
    """

    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint("debit_amount >= 0", name="debit_non_negative"),
        CheckConstraint("credit_amount >= 0", name="credit_non_negative"),
        CheckConstraint(
            "((debit_amount > 0 AND credit_amount = 0) OR (credit_amount > 0 AND debit_amount = 0))",
            name="one_sided_amount",
        ),
        UniqueConstraint("journal_entry_id", "line_no", name="uq_journal_lines_entry_line_no"),
        Index("ix_journal_lines_entry_id", "journal_entry_id"),
        Index("ix_journal_lines_account_id", "account_id"),
    )

    id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    journal_entry_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("journal_entries.id", ondelete="RESTRICT"),
        nullable=False,
    )
    account_id: Mapped[UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("chart_of_accounts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    line_no: Mapped[int] = mapped_column(Integer, nullable=False)
    debit_amount: Mapped[Decimal] = mapped_column(MONEY_NUMERIC, nullable=False, server_default=text("0"))
    credit_amount: Mapped[Decimal] = mapped_column(MONEY_NUMERIC, nullable=False, server_default=text("0"))
    memo: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )

