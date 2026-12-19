"""Finance core services (Phase D Step 1).

Deterministic accounting rules:
- Balances derive ONLY from posted journal lines.
- Draft/pending/approved transactions do not affect balances.
- Double-entry journals must balance (service + DB trigger/constraints).
- Posting is atomic and row-locked to prevent double posting.
- Corrections for posted items use reversal journals (append-only).

No AI runtime/provider here. No historical import. No seed financial data.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.permissions import Permission, role_has_permission
from app.models.finance import (
    ChartOfAccount,
    FinancialTransaction,
    JournalEntry,
    JournalLine,
    TransactionApproval,
)
from app.models.identity import User
from app.services.audit_service import record_audit_event

MONEY_Q = Decimal("0.01")
ZERO = Decimal("0.00")


class FinanceError(HTTPException):
    def __init__(self, status_code: int, detail: str):
        super().__init__(status_code=status_code, detail=detail)


def _now() -> datetime:
    return datetime.now(UTC)


def _q_money(amount: Decimal) -> Decimal:
    try:
        q = amount.quantize(MONEY_Q)
    except Exception as exc:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid amount format.") from exc
    if q <= ZERO:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Amount must be greater than zero.")
    return q


def _require_user_perm(actor: User, permission: Permission) -> None:
    if not role_has_permission(actor.role, permission):
        raise FinanceError(status.HTTP_403_FORBIDDEN, "Forbidden.")


def _is_owner(actor: User) -> bool:
    return str(actor.role) == "owner"


def _audit(
    db: Session,
    *,
    actor: User | None,
    action: str,
    entity_type: str,
    entity_id: UUID | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    correlation_id: UUID | None = None,
) -> None:
    record_audit_event(
        db,
        actor_type="user" if actor is not None else "system",
        actor_user_id=actor.id if actor else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        before=before,
        after=after,
        source_channel="web",
        correlation_id=correlation_id,
    )


# ---------------------- COA ----------------------

NORMAL_BY_TYPE = {
    "asset": "debit",
    "expense": "debit",
    "liability": "credit",
    "equity": "credit",
    "income": "credit",
}

ALLOWED_SUBTYPES = {
    "asset": {"cash", "bank", "accounts_receivable", "other_asset"},
    "liability": {"accounts_payable", "other_liability"},
    "equity": {"opening_balance_equity", "retained_earnings"},
    "income": {"sponsorship_income", "tournament_prize_income", "other_income"},
    "expense": {"player_salary", "coach_analyst_salary", "tournament_expenses", "jersey_equipment", "operations", "other_expense"},
}
CASH_EQUIVALENT_SUBTYPES = {"cash", "bank"}
ALLOWED_CASHFLOW_CATEGORIES = {"operating", "investing", "financing", "non_cash"}


def _normalize_subtype(account_type: str, subtype: str | None) -> str | None:
    if subtype is None:
        return None
    s = str(subtype).strip().lower()
    if not s:
        return None
    allowed = ALLOWED_SUBTYPES.get(account_type)
    if not allowed or s not in allowed:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "account_subtype does not match account_type.")
    return s


def _normalize_cashflow_category(value: str | None) -> str | None:
    if value is None:
        return None
    s = str(value).strip().lower()
    if not s:
        return None
    if s not in ALLOWED_CASHFLOW_CATEGORIES:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid cashflow_category.")
    return s


def create_chart_of_account(
    db: Session,
    *,
    actor: User,
    payload: dict[str, Any],
    correlation_id: UUID | None = None,
) -> ChartOfAccount:
    _require_user_perm(actor, Permission.FINANCE_CONFIG_MANAGE)
    account_type = str(payload["account_type"])
    normal = str(payload.get("normal_balance") or NORMAL_BY_TYPE[account_type])
    if NORMAL_BY_TYPE.get(account_type) != normal:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "normal_balance does not match account_type.")
    account_subtype = _normalize_subtype(account_type, payload.get("account_subtype"))
    cashflow_category = _normalize_cashflow_category(payload.get("cashflow_category"))

    parent_id = payload.get("parent_id")
    if parent_id is not None:
        parent = db.get(ChartOfAccount, parent_id)
        if parent is None:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Parent account not found.")
        if parent.account_type != account_type:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Parent account type must match child account type.")
        if parent.is_postable:
            # Parent may remain postable by design choice, but posting guard is separate.
            pass

    row = ChartOfAccount(
        code=str(payload["code"]).strip(),
        name=str(payload["name"]).strip(),
        category=(str(payload["category"]).strip() if payload.get("category") else None),
        account_type=account_type,
        account_subtype=account_subtype,
        cashflow_category=cashflow_category,
        normal_balance=normal,
        parent_id=parent_id,
        is_postable=bool(payload.get("is_postable", True)),
        is_active=bool(payload.get("is_active", True)),
        description=(str(payload["description"]).strip() if payload.get("description") else None),
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise FinanceError(status.HTTP_409_CONFLICT, "Chart of account code already exists or constraint violated.") from exc

    _audit(db, actor=actor, action="finance.coa.created", entity_type="chart_of_account", entity_id=row.id,
           after={"code": row.code, "name": row.name, "account_type": row.account_type, "account_subtype": row.account_subtype, "normal_balance": row.normal_balance},
           correlation_id=correlation_id)
    db.commit()
    db.refresh(row)
    return row


def list_chart_of_accounts(db: Session, *, actor: User) -> list[ChartOfAccount]:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    stmt = select(ChartOfAccount).order_by(ChartOfAccount.code.asc())
    return list(db.execute(stmt).scalars().all())


def get_chart_of_account(db: Session, *, actor: User, account_id: UUID) -> ChartOfAccount:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    row = db.get(ChartOfAccount, account_id)
    if row is None:
        raise FinanceError(status.HTTP_404_NOT_FOUND, "Chart of account not found.")
    return row


def _account_is_referenced(db: Session, account_id: UUID) -> bool:
    tx_ref = db.execute(
        select(FinancialTransaction.id).where(
            (FinancialTransaction.source_account_id == account_id) | (FinancialTransaction.destination_account_id == account_id)
        ).limit(1)
    ).scalar_one_or_none()
    if tx_ref is not None:
        return True
    jl_ref = db.execute(select(JournalLine.id).where(JournalLine.account_id == account_id).limit(1)).scalar_one_or_none()
    return jl_ref is not None


def update_chart_of_account(
    db: Session,
    *,
    actor: User,
    account_id: UUID,
    payload: dict[str, Any],
    correlation_id: UUID | None = None,
) -> ChartOfAccount:
    _require_user_perm(actor, Permission.FINANCE_CONFIG_MANAGE)
    row = db.get(ChartOfAccount, account_id)
    if row is None:
        raise FinanceError(status.HTTP_404_NOT_FOUND, "Chart of account not found.")
    before = {"name": row.name, "category": row.category, "account_subtype": row.account_subtype,
              "cashflow_category": row.cashflow_category, "parent_id": str(row.parent_id) if row.parent_id else None,
              "is_postable": row.is_postable, "is_active": row.is_active, "description": row.description}
    referenced = _account_is_referenced(db, row.id)

    if payload.get("name") is not None:
        name = str(payload["name"]).strip()
        if not name:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Name must not be blank.")
        row.name = name
    if "category" in payload:
        row.category = str(payload["category"]).strip() if payload.get("category") else None
    if "account_subtype" in payload:
        row.account_subtype = _normalize_subtype(row.account_type, payload.get("account_subtype"))
    if "cashflow_category" in payload:
        row.cashflow_category = _normalize_cashflow_category(payload.get("cashflow_category"))
    if "parent_id" in payload:
        parent_id = payload.get("parent_id")
        if parent_id == row.id:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account cannot be its own parent.")
        if parent_id is not None:
            parent = db.get(ChartOfAccount, parent_id)
            if parent is None:
                raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Parent account not found.")
            if parent.account_type != row.account_type:
                raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Parent account type must match child account type.")
        row.parent_id = parent_id
    if payload.get("is_postable") is not None:
        new_postable = bool(payload["is_postable"])
        if referenced and row.is_postable and not new_postable:
            # allow making non-postable only when no tx refs? safer to block when referenced
            raise FinanceError(status.HTTP_409_CONFLICT, "Referenced account cannot be made non-postable.")
        row.is_postable = new_postable
    if payload.get("is_active") is not None:
        new_active = bool(payload["is_active"])
        if referenced and row.is_active and not new_active:
            raise FinanceError(status.HTTP_409_CONFLICT, "Referenced account cannot be deactivated.")
        row.is_active = new_active
    if "description" in payload:
        row.description = str(payload["description"]).strip() if payload.get("description") else None
    row.updated_at = _now()
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise FinanceError(status.HTTP_409_CONFLICT, "Chart of account update violates constraints.") from exc
    _audit(db, actor=actor, action="finance.coa.updated", entity_type="chart_of_account", entity_id=row.id,
           before=before,
           after={"name": row.name, "category": row.category, "account_subtype": row.account_subtype,
                  "cashflow_category": row.cashflow_category, "parent_id": str(row.parent_id) if row.parent_id else None,
                  "is_postable": row.is_postable, "is_active": row.is_active, "description": row.description},
           correlation_id=correlation_id)
    db.commit()
    db.refresh(row)
    return row


# ---------------------- Transactions ----------------------

ALLOWED_TYPES = {"income", "expense", "transfer", "opening_balance", "adjustment"}
STATUS_DRAFT = "draft"
STATUS_PENDING = "pending_approval"
STATUS_APPROVED = "approved"
STATUS_POSTED = "posted"
STATUS_REJECTED = "rejected"
STATUS_CANCELLED = "cancelled"


def _generate_reference_no(db: Session, *, tx_date: date) -> str:
    # deterministic-enough unique reference; uniqueness enforced by DB.
    prefix = f"TX-{tx_date.strftime('%Y%m%d')}"
    for _ in range(5):
        candidate = f"{prefix}-{uuid4().hex[:8].upper()}"
        exists = db.execute(select(FinancialTransaction.id).where(FinancialTransaction.reference_no == candidate)).scalar_one_or_none()
        if exists is None:
            return candidate
    raise FinanceError(status.HTTP_500_INTERNAL_SERVER_ERROR, "Failed to generate transaction reference.")


def _get_account_or_422(db: Session, account_id: UUID, label: str) -> ChartOfAccount:
    row = db.get(ChartOfAccount, account_id)
    if row is None:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{label} account not found.")
    return row


def _validate_accounts_for_type(*, tx_type: str, source: ChartOfAccount, dest: ChartOfAccount) -> None:
    if source.id == dest.id:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Source and destination accounts must be different.")
    if not source.is_active or not dest.is_active:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Accounts must be active.")
    if not source.is_postable or not dest.is_postable:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Accounts must be postable.")
    # Deterministic mapping rules
    if tx_type == "income":
        if source.account_type != "asset" or source.account_subtype not in CASH_EQUIVALENT_SUBTYPES:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Income source must be a cash/bank asset account.")
        if dest.account_type != "income":
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Income destination must be an income account.")
    elif tx_type == "expense":
        if source.account_type != "expense":
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Expense source must be an expense account.")
        if dest.account_type != "asset" or dest.account_subtype not in CASH_EQUIVALENT_SUBTYPES:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Expense destination must be a cash/bank asset account.")
    elif tx_type == "transfer":
        if source.account_type != "asset" or dest.account_type != "asset":
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Transfer source and destination must be asset accounts.")
        if source.account_subtype not in CASH_EQUIVALENT_SUBTYPES or dest.account_subtype not in CASH_EQUIVALENT_SUBTYPES:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Transfer source and destination must be cash/bank accounts.")
    elif tx_type == "opening_balance":
        if source.account_type != "asset":
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Opening balance source must be an asset account.")
        if dest.account_type != "equity":
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Opening balance destination must be an equity account.")
    elif tx_type == "adjustment":
        if source.account_type not in NORMAL_BY_TYPE or dest.account_type not in NORMAL_BY_TYPE:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid account type for adjustment.")
    else:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid transaction type.")


def _serialize_tx(tx: FinancialTransaction) -> dict[str, Any]:
    return {
        "id": str(tx.id), "reference_no": tx.reference_no, "status": tx.status,
        "transaction_type": tx.transaction_type, "amount": str(tx.amount), "currency": tx.currency,
        "source_account_id": str(tx.source_account_id) if tx.source_account_id else None,
        "destination_account_id": str(tx.destination_account_id) if tx.destination_account_id else None,
    }


def create_transaction_draft(
    db: Session,
    *,
    actor: User,
    payload: dict[str, Any],
    correlation_id: UUID | None = None,
) -> FinancialTransaction:
    _require_user_perm(actor, Permission.FINANCE_DRAFT_CREATE)
    tx_type = str(payload["transaction_type"])
    if tx_type not in ALLOWED_TYPES:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid transaction type.")
    amount = _q_money(Decimal(str(payload["amount"])))
    tx_date = payload["transaction_date"]
    if not isinstance(tx_date, date):
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid transaction date.")

    source = _get_account_or_422(db, UUID(str(payload["source_account_id"])), "Source")
    dest = _get_account_or_422(db, UUID(str(payload["destination_account_id"])), "Destination")
    _validate_accounts_for_type(tx_type=tx_type, source=source, dest=dest)

    ref = str(payload["reference_no"]).strip() if payload.get("reference_no") else _generate_reference_no(db, tx_date=tx_date)
    if not ref:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "reference_no must not be blank.")

    tx = FinancialTransaction(
        reference_no=ref,
        idempotency_key=(str(payload["idempotency_key"]).strip() if payload.get("idempotency_key") else None),
        transaction_date=tx_date,
        transaction_type=tx_type,
        status=STATUS_DRAFT,
        amount=amount,
        currency="IDR",
        description=str(payload["description"]).strip(),
        category=(str(payload["category"]).strip() if payload.get("category") else None),
        counterparty=(str(payload["counterparty"]).strip() if payload.get("counterparty") else None),
        notes=(str(payload["notes"]).strip() if payload.get("notes") else None),
        source_account_id=source.id,
        destination_account_id=dest.id,
        created_by_user_id=actor.id,
    )
    db.add(tx)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        # idempotency key replay: return existing if same actor/key exists
        if payload.get("idempotency_key"):
            existing = db.execute(select(FinancialTransaction).where(FinancialTransaction.idempotency_key == str(payload["idempotency_key"]).strip())).scalar_one_or_none()
            if existing is not None and existing.created_by_user_id == actor.id:
                return existing
        raise FinanceError(status.HTTP_409_CONFLICT, "Transaction reference/idempotency conflict or constraint violation.") from exc

    _audit(db, actor=actor, action="finance.tx.created_draft", entity_type="financial_transaction", entity_id=tx.id,
           after=_serialize_tx(tx), correlation_id=correlation_id)
    db.commit()
    db.refresh(tx)
    return tx

def get_transaction(db: Session, *, actor: User, tx_id: UUID) -> FinancialTransaction:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    tx = db.get(FinancialTransaction, tx_id)
    if tx is None:
        raise FinanceError(status.HTTP_404_NOT_FOUND, "Transaction not found.")
    return tx


def list_transactions(
    db: Session,
    *,
    actor: User,
    status_filter: str | None = None,
    limit: int = 100,
) -> list[FinancialTransaction]:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    stmt = select(FinancialTransaction)
    if status_filter:
        stmt = stmt.where(FinancialTransaction.status == status_filter)
    stmt = stmt.order_by(FinancialTransaction.created_at.desc()).limit(max(1, min(limit, 500)))
    return list(db.execute(stmt).scalars().all())


def list_pending_approvals(db: Session, *, actor: User) -> list[FinancialTransaction]:
    _require_user_perm(actor, Permission.FINANCE_APPROVE)
    stmt = (
        select(FinancialTransaction)
        .where(FinancialTransaction.status == STATUS_PENDING)
        .order_by(FinancialTransaction.submitted_at.asc(), FinancialTransaction.created_at.asc())
    )
    return list(db.execute(stmt).scalars().all())



def list_transaction_approvals(db: Session, *, actor: User, tx_id: UUID) -> list[TransactionApproval]:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    tx = db.get(FinancialTransaction, tx_id)
    if tx is None:
        raise FinanceError(status.HTTP_404_NOT_FOUND, "Transaction not found.")
    stmt = select(TransactionApproval).where(TransactionApproval.transaction_id == tx_id).order_by(TransactionApproval.created_at.asc())
    return list(db.execute(stmt).scalars().all())


def update_transaction_draft(
    db: Session,
    *,
    actor: User,
    tx_id: UUID,
    payload: dict[str, Any],
    correlation_id: UUID | None = None,
) -> FinancialTransaction:
    _require_user_perm(actor, Permission.FINANCE_DRAFT_UPDATE)
    tx = db.get(FinancialTransaction, tx_id)
    if tx is None:
        raise FinanceError(status.HTTP_404_NOT_FOUND, "Transaction not found.")
    if tx.status != STATUS_DRAFT:
        raise FinanceError(status.HTTP_409_CONFLICT, "Only draft transactions can be updated.")
    if not _is_owner(actor) and tx.created_by_user_id != actor.id:
        # Owner may update; non-owner draft update is not part of current web roles.
        raise FinanceError(status.HTTP_403_FORBIDDEN, "Forbidden.")

    before = _serialize_tx(tx)

    if payload.get("transaction_date") is not None:
        if not isinstance(payload["transaction_date"], date):
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid transaction date.")
        tx.transaction_date = payload["transaction_date"]
    if payload.get("transaction_type") is not None:
        tx_type = str(payload["transaction_type"])
        if tx_type not in ALLOWED_TYPES:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Invalid transaction type.")
        tx.transaction_type = tx_type
    if payload.get("amount") is not None:
        tx.amount = _q_money(Decimal(str(payload["amount"])))
    if payload.get("description") is not None:
        desc = str(payload["description"]).strip()
        if not desc:
            raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Description must not be blank.")
        tx.description = desc
    if "category" in payload:
        tx.category = str(payload["category"]).strip() if payload.get("category") else None
    if "counterparty" in payload:
        tx.counterparty = str(payload["counterparty"]).strip() if payload.get("counterparty") else None
    if "notes" in payload:
        tx.notes = str(payload["notes"]).strip() if payload.get("notes") else None

    source_id = payload.get("source_account_id") or tx.source_account_id
    dest_id = payload.get("destination_account_id") or tx.destination_account_id
    if source_id is None or dest_id is None:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Source and destination accounts are required.")
    source = _get_account_or_422(db, UUID(str(source_id)), "Source")
    dest = _get_account_or_422(db, UUID(str(dest_id)), "Destination")
    _validate_accounts_for_type(tx_type=tx.transaction_type, source=source, dest=dest)
    tx.source_account_id = source.id
    tx.destination_account_id = dest.id
    tx.updated_at = _now()

    db.add(tx)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise FinanceError(status.HTTP_409_CONFLICT, "Transaction update violates constraints.") from exc

    _audit(db, actor=actor, action="finance.tx.updated_draft", entity_type="financial_transaction", entity_id=tx.id,
           before=before, after=_serialize_tx(tx), correlation_id=correlation_id)
    db.commit()
    db.refresh(tx)
    return tx


def _require_tx_for_action(db: Session, tx_id: UUID) -> FinancialTransaction:
    tx = db.execute(
        select(FinancialTransaction).where(FinancialTransaction.id == tx_id).with_for_update()
    ).scalar_one_or_none()
    if tx is None:
        raise FinanceError(status.HTTP_404_NOT_FOUND, "Transaction not found.")
    return tx


def _add_approval_record(
    db: Session,
    *,
    tx: FinancialTransaction,
    action: str,
    actor: User,
    note: str | None,
    correlation_id: UUID | None,
    metadata: dict | None = None,
) -> None:
    rec = TransactionApproval(
        transaction_id=tx.id,
        action=action,
        actor_user_id=actor.id,
        note=(note.strip() if note else None),
        correlation_id=correlation_id,
        metadata_json=metadata,
    )
    db.add(rec)

def submit_transaction_for_approval(
    db: Session,
    *,
    actor: User,
    tx_id: UUID,
    note: str | None = None,
    correlation_id: UUID | None = None,
) -> FinancialTransaction:
    _require_user_perm(actor, Permission.FINANCE_DRAFT_UPDATE)
    tx = _require_tx_for_action(db, tx_id)
    if tx.status != STATUS_DRAFT:
        raise FinanceError(status.HTTP_409_CONFLICT, "Only draft transactions can be submitted.")
    if not _is_owner(actor) and tx.created_by_user_id != actor.id:
        raise FinanceError(status.HTTP_403_FORBIDDEN, "Forbidden.")
    # validate accounts still valid at submit
    source = _get_account_or_422(db, tx.source_account_id, "Source")
    dest = _get_account_or_422(db, tx.destination_account_id, "Destination")
    _validate_accounts_for_type(tx_type=tx.transaction_type, source=source, dest=dest)
    if tx.amount is None or Decimal(str(tx.amount)) <= ZERO:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Amount must be greater than zero.")

    before = _serialize_tx(tx)
    tx.status = STATUS_PENDING
    tx.submitted_at = _now()
    tx.submitted_by_user_id = actor.id
    tx.updated_at = _now()
    _add_approval_record(db, tx=tx, action="submitted", actor=actor, note=note, correlation_id=correlation_id)
    db.add(tx)
    _audit(db, actor=actor, action="finance.tx.submitted", entity_type="financial_transaction", entity_id=tx.id,
           before=before, after=_serialize_tx(tx), correlation_id=correlation_id)
    db.commit()
    db.refresh(tx)
    return tx


def approve_transaction(
    db: Session,
    *,
    actor: User,
    tx_id: UUID,
    note: str | None = None,
    correlation_id: UUID | None = None,
) -> FinancialTransaction:
    _require_user_perm(actor, Permission.FINANCE_APPROVE)
    tx = _require_tx_for_action(db, tx_id)
    if tx.status != STATUS_PENDING:
        raise FinanceError(status.HTTP_409_CONFLICT, "Only pending transactions can be approved.")
    # owner-only by permission matrix (management has no approve perm), but be explicit.
    if not role_has_permission(actor.role, Permission.FINANCE_APPROVE):
        raise FinanceError(status.HTTP_403_FORBIDDEN, "Forbidden.")
    before = _serialize_tx(tx)
    tx.status = STATUS_APPROVED
    tx.approved_at = _now()
    tx.approved_by_user_id = actor.id
    tx.updated_at = _now()
    _add_approval_record(db, tx=tx, action="approved", actor=actor, note=note, correlation_id=correlation_id)
    db.add(tx)
    _audit(db, actor=actor, action="finance.tx.approved", entity_type="financial_transaction", entity_id=tx.id,
           before=before, after=_serialize_tx(tx), correlation_id=correlation_id)
    db.commit()
    db.refresh(tx)
    return tx


def reject_transaction(
    db: Session,
    *,
    actor: User,
    tx_id: UUID,
    note: str | None = None,
    correlation_id: UUID | None = None,
) -> FinancialTransaction:
    _require_user_perm(actor, Permission.FINANCE_APPROVE)
    tx = _require_tx_for_action(db, tx_id)
    if tx.status != STATUS_PENDING:
        raise FinanceError(status.HTTP_409_CONFLICT, "Only pending transactions can be rejected.")
    if not note or not str(note).strip():
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Rejection note is required.")
    before = _serialize_tx(tx)
    tx.status = STATUS_REJECTED
    tx.rejected_at = _now()
    tx.rejected_by_user_id = actor.id
    tx.rejection_reason = str(note).strip()
    tx.updated_at = _now()
    _add_approval_record(db, tx=tx, action="rejected", actor=actor, note=note, correlation_id=correlation_id)
    db.add(tx)
    _audit(db, actor=actor, action="finance.tx.rejected", entity_type="financial_transaction", entity_id=tx.id,
           before=before, after=_serialize_tx(tx), correlation_id=correlation_id)
    db.commit()
    db.refresh(tx)
    return tx


def cancel_transaction(
    db: Session,
    *,
    actor: User,
    tx_id: UUID,
    note: str | None = None,
    correlation_id: UUID | None = None,
) -> FinancialTransaction:
    # Owner can cancel draft/pending/approved (not posted). Uses draft update/manage authority.
    _require_user_perm(actor, Permission.FINANCE_DRAFT_UPDATE)
    tx = _require_tx_for_action(db, tx_id)
    if tx.status not in {STATUS_DRAFT, STATUS_PENDING, STATUS_APPROVED}:
        raise FinanceError(status.HTTP_409_CONFLICT, "Only non-posted transactions can be cancelled.")
    if not _is_owner(actor) and tx.created_by_user_id != actor.id:
        raise FinanceError(status.HTTP_403_FORBIDDEN, "Forbidden.")
    before = _serialize_tx(tx)
    tx.status = STATUS_CANCELLED
    tx.cancelled_at = _now()
    tx.cancelled_by_user_id = actor.id
    tx.cancel_reason = (str(note).strip() if note else None)
    tx.updated_at = _now()
    _add_approval_record(db, tx=tx, action="cancelled", actor=actor, note=note, correlation_id=correlation_id)
    db.add(tx)
    _audit(db, actor=actor, action="finance.tx.cancelled", entity_type="financial_transaction", entity_id=tx.id,
           before=before, after=_serialize_tx(tx), correlation_id=correlation_id)
    db.commit()
    db.refresh(tx)
    return tx

def _journal_lines_for_transaction(tx: FinancialTransaction, *, source: ChartOfAccount, dest: ChartOfAccount) -> list[dict[str, Any]]:
    """Return deterministic double-entry lines for a transaction.

    Rules (per approval):
    - Income:      Dr Asset (source/cash-bank), Cr Income (dest)
    - Expense:     Dr Expense (source), Cr Asset (dest/cash-bank)
    - Transfer:    Dr Destination Asset, Cr Source Asset
    - Opening bal: Dr Asset (source), Cr Opening Equity (dest)
    - Adjustment:  Dr Source account, Cr Destination account (owner-controlled, validated active/postable)
                   (explicit generic deterministic rule; signs follow account normal side not used here -
                    caller must choose accounts intentionally)
    """
    amt = _q_money(Decimal(str(tx.amount)))
    t = tx.transaction_type
    if t == "income":
        # source is cash/bank asset receiving money; dest is income account
        return [
            {"account_id": source.id, "line_no": 1, "debit_amount": amt, "credit_amount": ZERO, "memo": "Cash/Bank in (income)"},
            {"account_id": dest.id,   "line_no": 2, "debit_amount": ZERO, "credit_amount": amt, "memo": "Income recognized"},
        ]
    if t == "expense":
        # source is expense account; dest is cash/bank asset paying money
        return [
            {"account_id": source.id, "line_no": 1, "debit_amount": amt, "credit_amount": ZERO, "memo": "Expense recognized"},
            {"account_id": dest.id,   "line_no": 2, "debit_amount": ZERO, "credit_amount": amt, "memo": "Cash/Bank out (expense)"},
        ]
    if t == "transfer":
        # dest receives asset, source gives asset
        return [
            {"account_id": dest.id,   "line_no": 1, "debit_amount": amt, "credit_amount": ZERO, "memo": "Transfer in"},
            {"account_id": source.id, "line_no": 2, "debit_amount": ZERO, "credit_amount": amt, "memo": "Transfer out"},
        ]
    if t == "opening_balance":
        # source is asset being opened; dest is opening equity
        return [
            {"account_id": source.id, "line_no": 1, "debit_amount": amt, "credit_amount": ZERO, "memo": "Opening asset balance"},
            {"account_id": dest.id,   "line_no": 2, "debit_amount": ZERO, "credit_amount": amt, "memo": "Opening equity"},
        ]
    if t == "adjustment":
        # Deterministic owner-controlled convention: debit source account, credit destination account.
        # UI/service callers must pick accounts so the accounting meaning is correct.
        return [
            {"account_id": source.id, "line_no": 1, "debit_amount": amt, "credit_amount": ZERO, "memo": "Adjustment debit"},
            {"account_id": dest.id,   "line_no": 2, "debit_amount": ZERO, "credit_amount": amt, "memo": "Adjustment credit"},
        ]
    raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unsupported transaction type.")


def _assert_balanced(lines: list[dict[str, Any]]) -> None:
    debit = sum((Decimal(str(l["debit_amount"])) for l in lines), ZERO)
    credit = sum((Decimal(str(l["credit_amount"])) for l in lines), ZERO)
    if debit != credit:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Journal is not balanced.")
    if debit <= ZERO:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Journal total must be positive.")
    if len(lines) < 2:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Journal must have at least 2 lines.")


def _generate_entry_no(db: Session, *, entry_date: date) -> str:
    prefix = f"JE-{entry_date.strftime('%Y%m%d')}"
    for _ in range(5):
        candidate = f"{prefix}-{uuid4().hex[:8].upper()}"
        exists = db.execute(select(JournalEntry.id).where(JournalEntry.entry_no == candidate)).scalar_one_or_none()
        if exists is None:
            return candidate
    raise FinanceError(status.HTTP_500_INTERNAL_SERVER_ERROR, "Failed to generate journal entry number.")


def post_transaction(
    db: Session,
    *,
    actor: User,
    tx_id: UUID,
    note: str | None = None,
    correlation_id: UUID | None = None,
) -> FinancialTransaction:
    """Post an approved transaction atomically.

    - Locks the transaction row (FOR UPDATE).
    - Idempotent: if already posted, returns it (no second journal).
    - Creates immutable balanced journal entry + lines.
    - Marks transaction posted.
    """
    _require_user_perm(actor, Permission.FINANCE_POST)
    if not _is_owner(actor):
        # defense in depth; permission already owner-only in matrix
        raise FinanceError(status.HTTP_403_FORBIDDEN, "Forbidden.")

    tx = _require_tx_for_action(db, tx_id)
    if tx.status == STATUS_POSTED:
        # Idempotent no-op: do not create duplicate journal.
        existing = db.execute(select(JournalEntry).where(JournalEntry.transaction_id == tx.id)).scalar_one_or_none()
        if existing is None:
            raise FinanceError(status.HTTP_409_CONFLICT, "Posted transaction is missing its journal entry.")
        return tx
    if tx.status != STATUS_APPROVED:
        raise FinanceError(status.HTTP_409_CONFLICT, "Only approved transactions can be posted.")
    if tx.transaction_type == "adjustment" and not (note and str(note).strip()):
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Adjustment posting requires a reason/note.")

    # Ensure no existing journal for this tx (double-posting guard)
    existing = db.execute(select(JournalEntry.id).where(JournalEntry.transaction_id == tx.id)).scalar_one_or_none()
    if existing is not None:
        # defensive: should not happen given unique constraint
        tx.status = STATUS_POSTED
        if tx.posted_at is None:
            tx.posted_at = _now()
        if tx.posted_by_user_id is None:
            tx.posted_by_user_id = actor.id
        db.add(tx)
        db.commit()
        db.refresh(tx)
        return tx

    source = _get_account_or_422(db, tx.source_account_id, "Source")
    dest = _get_account_or_422(db, tx.destination_account_id, "Destination")
    _validate_accounts_for_type(tx_type=tx.transaction_type, source=source, dest=dest)
    lines = _journal_lines_for_transaction(tx, source=source, dest=dest)
    _assert_balanced(lines)

    now = _now()
    entry = JournalEntry(
        entry_no=_generate_entry_no(db, entry_date=tx.transaction_date),
        transaction_id=tx.id,
        reversal_of_journal_entry_id=None,
        entry_date=tx.transaction_date,
        description=f"Post {tx.reference_no}: {tx.description}",
        status="posted",
        posted_by_user_id=actor.id,
        posted_at=now,
        source_type="financial_transaction",
        correlation_id=correlation_id,
    )
    db.add(entry)
    db.flush()  # get entry.id

    for line in lines:
        db.add(JournalLine(
            journal_entry_id=entry.id,
            account_id=line["account_id"],
            line_no=line["line_no"],
            debit_amount=line["debit_amount"],
            credit_amount=line["credit_amount"],
            memo=line["memo"],
        ))

    before = _serialize_tx(tx)
    tx.status = STATUS_POSTED
    tx.posted_at = now
    tx.posted_by_user_id = actor.id
    tx.updated_at = now
    _add_approval_record(db, tx=tx, action="posted", actor=actor, note=note, correlation_id=correlation_id,
                         metadata={"journal_entry_id": str(entry.id), "entry_no": entry.entry_no})
    db.add(tx)

    _audit(db, actor=actor, action="finance.tx.posted", entity_type="financial_transaction", entity_id=tx.id,
           before=before, after={**_serialize_tx(tx), "journal_entry_id": str(entry.id), "entry_no": entry.entry_no},
           correlation_id=correlation_id)
    _audit(db, actor=actor, action="finance.journal.posted", entity_type="journal_entry", entity_id=entry.id,
           after={"entry_no": entry.entry_no, "transaction_id": str(tx.id), "line_count": len(lines)},
           correlation_id=correlation_id)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        # If unique/trigger conflict happened due to race, surface safe conflict.
        # Re-read to return idempotent result when already posted.
        fresh = db.get(FinancialTransaction, tx_id)
        if fresh is not None and fresh.status == STATUS_POSTED:
            return fresh
        raise FinanceError(status.HTTP_409_CONFLICT, "Posting failed due to constraint conflict.") from exc

    db.refresh(tx)
    return tx

def reverse_transaction(
    db: Session,
    *,
    actor: User,
    tx_id: UUID,
    note: str | None = None,
    correlation_id: UUID | None = None,
) -> JournalEntry:
    """Reverse a POSTED transaction by creating a new immutable reversal journal.

    - Does NOT modify/delete the original posted journal or lines.
    - Does NOT change the posted transaction amount/accounts.
    - Creates a new journal entry with lines swapped (debit<->credit).
    - Marks that the original journal has been reversed via link on reversal entry.
    """
    _require_user_perm(actor, Permission.FINANCE_REVERSE)
    if not _is_owner(actor):
        raise FinanceError(status.HTTP_403_FORBIDDEN, "Forbidden.")
    if not note or not str(note).strip():
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Reversal note is required.")
    if len(str(note).strip()) > 500:
        raise FinanceError(status.HTTP_422_UNPROCESSABLE_CONTENT, "Reversal note too long.")

    tx = _require_tx_for_action(db, tx_id)
    if tx.status != STATUS_POSTED:
        raise FinanceError(status.HTTP_409_CONFLICT, "Only posted transactions can be reversed.")

    original = db.execute(
        select(JournalEntry).where(JournalEntry.transaction_id == tx.id)
    ).scalar_one_or_none()
    if original is None:
        raise FinanceError(status.HTTP_409_CONFLICT, "Posted transaction has no journal entry.")

    existing_reversal = db.execute(
        select(JournalEntry.id).where(JournalEntry.reversal_of_journal_entry_id == original.id)
    ).scalar_one_or_none()
    if existing_reversal is not None:
        # idempotent safety: refuse duplicate reversal
        raise FinanceError(status.HTTP_409_CONFLICT, "Transaction journal has already been reversed.")

    original_lines = list(db.execute(
        select(JournalLine).where(JournalLine.journal_entry_id == original.id).order_by(JournalLine.line_no.asc())
    ).scalars().all())
    if len(original_lines) < 2:
        raise FinanceError(status.HTTP_409_CONFLICT, "Original journal is invalid.")

    now = _now()
    # Preserve uniqueness of original posted journal per tx (transaction_id unique).
    # Reversal links to original journal via reversal_of_journal_entry_id and keeps
    # transaction reference in description/metadata/audit (no direct tx FK).
    reversal = JournalEntry(
        entry_no=_generate_entry_no(db, entry_date=now.date()),
        transaction_id=None,
        reversal_of_journal_entry_id=original.id,
        entry_date=now.date(),
        description=f"Reversal of {original.entry_no} ({tx.reference_no}): {str(note).strip()}",
        status="posted",
        posted_by_user_id=actor.id,
        posted_at=now,
        source_type="transaction_reversal",
        correlation_id=correlation_id,
    )
    db.add(reversal)
    db.flush()

    for line in original_lines:
        db.add(JournalLine(
            journal_entry_id=reversal.id,
            account_id=line.account_id,
            line_no=line.line_no,
            debit_amount=line.credit_amount,   # swap
            credit_amount=line.debit_amount,   # swap
            memo=f"Reversal: {line.memo}" if line.memo else "Reversal",
        ))

    _add_approval_record(db, tx=tx, action="reversed", actor=actor, note=note, correlation_id=correlation_id,
                         metadata={"original_journal_entry_id": str(original.id), "reversal_journal_entry_id": str(reversal.id)})
    tx.updated_at = now
    db.add(tx)

    _audit(db, actor=actor, action="finance.tx.reversed", entity_type="financial_transaction", entity_id=tx.id,
           before={"transaction_id": str(tx.id), "original_journal_entry_id": str(original.id)},
           after={"transaction_id": str(tx.id), "reversal_journal_entry_id": str(reversal.id), "reversal_entry_no": reversal.entry_no},
           correlation_id=correlation_id)
    _audit(db, actor=actor, action="finance.journal.reversal_posted", entity_type="journal_entry", entity_id=reversal.id,
           after={"reversal_of_journal_entry_id": str(original.id), "entry_no": reversal.entry_no},
           correlation_id=correlation_id)

    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise FinanceError(status.HTTP_409_CONFLICT, "Reversal failed due to constraint conflict.") from exc

    db.refresh(reversal)
    return reversal


# ---------------------- Journals / balances (posted only) ----------------------

def list_journal_entries(db: Session, *, actor: User, limit: int = 200) -> list[JournalEntry]:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    stmt = select(JournalEntry).order_by(JournalEntry.posted_at.desc()).limit(max(1, min(limit, 500)))
    return list(db.execute(stmt).scalars().all())


def get_journal_entry(db: Session, *, actor: User, journal_entry_id: UUID) -> JournalEntry:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    row = db.get(JournalEntry, journal_entry_id)
    if row is None:
        raise FinanceError(status.HTTP_404_NOT_FOUND, "Journal entry not found.")
    return row


def list_journal_lines(db: Session, *, actor: User, journal_entry_id: UUID) -> list[JournalLine]:
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    # ensure exists
    _ = get_journal_entry(db, actor=actor, journal_entry_id=journal_entry_id)
    stmt = select(JournalLine).where(JournalLine.journal_entry_id == journal_entry_id).order_by(JournalLine.line_no.asc())
    return list(db.execute(stmt).scalars().all())


def _compute_account_balances_rows(db: Session) -> list[dict[str, Any]]:
    stmt = (
        select(
            ChartOfAccount.id.label("account_id"),
            ChartOfAccount.code,
            ChartOfAccount.name,
            ChartOfAccount.account_type,
            ChartOfAccount.account_subtype,
            ChartOfAccount.normal_balance,
            func.coalesce(func.sum(JournalLine.debit_amount), 0).label("debit_total"),
            func.coalesce(func.sum(JournalLine.credit_amount), 0).label("credit_total"),
        )
        .select_from(ChartOfAccount)
        .outerjoin(JournalLine, JournalLine.account_id == ChartOfAccount.id)
        .outerjoin(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
        .where((JournalEntry.id.is_(None)) | (JournalEntry.status == "posted"))
        .group_by(ChartOfAccount.id, ChartOfAccount.code, ChartOfAccount.name, ChartOfAccount.account_type, ChartOfAccount.account_subtype, ChartOfAccount.normal_balance)
        .order_by(ChartOfAccount.code.asc())
    )
    rows = db.execute(stmt).all()
    result: list[dict[str, Any]] = []
    for r in rows:
        debit = Decimal(str(r.debit_total)).quantize(MONEY_Q)
        credit = Decimal(str(r.credit_total)).quantize(MONEY_Q)
        if r.normal_balance == "debit":
            balance = (debit - credit).quantize(MONEY_Q)
        else:
            balance = (credit - debit).quantize(MONEY_Q)
        result.append({
            "account_id": r.account_id,
            "code": r.code,
            "name": r.name,
            "account_type": r.account_type,
            "account_subtype": r.account_subtype,
            "normal_balance": r.normal_balance,
            "debit_total": debit,
            "credit_total": credit,
            "balance": balance,
        })
    return result


def compute_account_balances(db: Session, *, actor: User) -> list[dict[str, Any]]:
    """Compute balances from POSTED journal lines only (owner-permission gated)."""
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    return _compute_account_balances_rows(db)


def _compute_cashflow_summary_rows(db: Session) -> dict[str, Any]:
    balances = _compute_account_balances_rows(db)
    cash_on_hand = sum((b["balance"] for b in balances if b["account_type"] == "asset" and b.get("account_subtype") == "cash"), ZERO).quantize(MONEY_Q)
    bank_balance = sum((b["balance"] for b in balances if b["account_type"] == "asset" and b.get("account_subtype") == "bank"), ZERO).quantize(MONEY_Q)
    accounts_receivable = sum((b["balance"] for b in balances if b["account_type"] == "asset" and b.get("account_subtype") == "accounts_receivable"), ZERO).quantize(MONEY_Q)
    accounts_payable = sum((b["balance"] for b in balances if b["account_type"] == "liability" and b.get("account_subtype") == "accounts_payable"), ZERO).quantize(MONEY_Q)
    total_income = sum((b["balance"] for b in balances if b["account_type"] == "income"), ZERO).quantize(MONEY_Q)
    total_expense = sum((b["balance"] for b in balances if b["account_type"] == "expense"), ZERO).quantize(MONEY_Q)
    net = (total_income - total_expense).quantize(MONEY_Q)
    return {
        "cash_on_hand": cash_on_hand,
        "bank_balance": bank_balance,
        "total_cash_and_cash_equivalents": (cash_on_hand + bank_balance).quantize(MONEY_Q),
        "accounts_receivable": accounts_receivable,
        "accounts_payable": accounts_payable,
        "total_income": total_income,
        "total_expense": total_expense,
        "net_cashflow": net,
        "currency": "IDR",
    }


def compute_cashflow_summary(db: Session, *, actor: User) -> dict[str, Any]:
    """Compute summary from POSTED journals only (owner-permission gated)."""
    _require_user_perm(actor, Permission.FINANCE_RAW_READ)
    return _compute_cashflow_summary_rows(db)


def compute_cashflow_summary_aggregate(db: Session) -> dict[str, Any]:
    """Aggregate-only summary from POSTED journals for executive dashboard.

    No transaction details. Caller must enforce dashboard permission.
    """
    return _compute_cashflow_summary_rows(db)

