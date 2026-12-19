"""Pydantic schemas for Phase D Finance Core."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

AccountType = Literal["asset", "liability", "equity", "income", "expense"]
NormalBalance = Literal["debit", "credit"]
AccountSubtype = Literal[
    "cash","bank","accounts_receivable","other_asset",
    "accounts_payable","other_liability",
    "opening_balance_equity","retained_earnings",
    "sponsorship_income","tournament_prize_income","other_income",
    "player_salary","coach_analyst_salary","tournament_expenses","jersey_equipment","operations","other_expense",
]
CashflowCategory = Literal["operating","investing","financing","non_cash"]
TxType = Literal["income", "expense", "transfer", "opening_balance", "adjustment"]
TxStatus = Literal["draft", "pending_approval", "approved", "posted", "rejected", "cancelled"]


def _money(v: Decimal) -> Decimal:
    # quantize/validate at service too; schema enforces positive/scale.
    if v != v.quantize(Decimal("0.01")):
        # allow values like 1 or 1.2 but normalize check in service; keep simple
        pass
    return v


class ChartOfAccountCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    name: str = Field(..., min_length=1, max_length=160)
    category: str | None = Field(default=None, max_length=64)
    account_type: AccountType
    account_subtype: AccountSubtype | None = None
    cashflow_category: CashflowCategory | None = None
    normal_balance: NormalBalance | None = None
    parent_id: UUID | None = None
    is_postable: bool = True
    is_active: bool = True
    description: str | None = None

    @field_validator("code", "name")
    @classmethod
    def _strip_non_empty(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("must not be blank")
        return s


class ChartOfAccountUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=160)
    category: str | None = Field(default=None, max_length=64)
    account_subtype: AccountSubtype | None = None
    cashflow_category: CashflowCategory | None = None
    parent_id: UUID | None = None
    is_postable: bool | None = None
    is_active: bool | None = None
    description: str | None = None


class ChartOfAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    category: str | None
    account_type: AccountType
    account_subtype: AccountSubtype | None
    cashflow_category: CashflowCategory | None
    normal_balance: NormalBalance
    parent_id: UUID | None
    is_postable: bool
    is_active: bool
    description: str | None
    created_at: datetime
    updated_at: datetime


class TransactionDraftCreate(BaseModel):
    reference_no: str | None = Field(default=None, min_length=1, max_length=64)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)
    transaction_date: date
    transaction_type: TxType
    amount: Decimal = Field(..., gt=Decimal("0"))
    currency: Literal["IDR"] = "IDR"
    description: str = Field(..., min_length=1)
    category: str | None = Field(default=None, max_length=64)
    counterparty: str | None = Field(default=None, max_length=160)
    notes: str | None = None
    source_account_id: UUID
    destination_account_id: UUID

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("description must not be blank")
        return s

    @model_validator(mode="after")
    def _accounts_distinct(self) -> "TransactionDraftCreate":
        if self.source_account_id == self.destination_account_id:
            raise ValueError("source_account_id and destination_account_id must be different")
        return self


class TransactionDraftUpdate(BaseModel):
    transaction_date: date | None = None
    transaction_type: TxType | None = None
    amount: Decimal | None = Field(default=None, gt=Decimal("0"))
    description: str | None = Field(default=None, min_length=1)
    category: str | None = Field(default=None, max_length=64)
    counterparty: str | None = Field(default=None, max_length=160)
    notes: str | None = None
    source_account_id: UUID | None = None
    destination_account_id: UUID | None = None


class TransactionActionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=128)


class FinancialTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    reference_no: str
    idempotency_key: str | None
    transaction_date: date
    recorded_at: datetime
    transaction_type: TxType
    status: TxStatus
    amount: Decimal
    currency: str
    description: str
    category: str | None
    counterparty: str | None
    notes: str | None
    source_account_id: UUID | None
    destination_account_id: UUID | None
    created_by_user_id: UUID
    submitted_by_user_id: UUID | None
    approved_by_user_id: UUID | None
    posted_by_user_id: UUID | None
    rejected_by_user_id: UUID | None
    cancelled_by_user_id: UUID | None
    submitted_at: datetime | None
    approved_at: datetime | None
    posted_at: datetime | None
    rejected_at: datetime | None
    cancelled_at: datetime | None
    rejection_reason: str | None
    cancel_reason: str | None
    created_at: datetime
    updated_at: datetime


class TransactionListResponse(BaseModel):
    status: str = "ok"
    items: list[FinancialTransactionOut]


class JournalLineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    journal_entry_id: UUID
    account_id: UUID
    line_no: int
    debit_amount: Decimal
    credit_amount: Decimal
    memo: str | None
    created_at: datetime


class JournalEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    entry_no: str
    transaction_id: UUID | None
    reversal_of_journal_entry_id: UUID | None
    entry_date: date
    description: str
    status: Literal["posted"]
    posted_by_user_id: UUID | None
    posted_at: datetime
    source_type: str
    correlation_id: UUID | None
    created_at: datetime
    lines: list[JournalLineOut] = Field(default_factory=list)


class JournalListResponse(BaseModel):
    status: str = "ok"
    items: list[JournalEntryOut]


class AccountBalanceOut(BaseModel):
    account_id: UUID
    code: str
    name: str
    account_type: AccountType
    account_subtype: AccountSubtype | None = None
    normal_balance: NormalBalance
    debit_total: Decimal
    credit_total: Decimal
    balance: Decimal


class BalancesResponse(BaseModel):
    status: str = "ok"
    as_of: datetime
    items: list[AccountBalanceOut]


class CashflowSummaryOut(BaseModel):
    cash_on_hand: Decimal
    bank_balance: Decimal
    total_cash_and_cash_equivalents: Decimal
    accounts_receivable: Decimal
    accounts_payable: Decimal
    total_income: Decimal
    total_expense: Decimal
    net_cashflow: Decimal
    currency: Literal["IDR"] = "IDR"


class CashflowSummaryResponse(BaseModel):
    status: str = "ok"
    as_of: datetime
    summary: CashflowSummaryOut
    notes: list[str] = Field(default_factory=list)


class PendingApprovalsResponse(BaseModel):
    status: str = "ok"
    items: list[FinancialTransactionOut]


class TransactionApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    transaction_id: UUID
    action: str
    actor_user_id: UUID
    note: str | None
    correlation_id: UUID | None
    metadata_json: dict | None = None
    created_at: datetime


class TransactionApprovalListResponse(BaseModel):
    status: str = "ok"
    items: list[TransactionApprovalOut]
