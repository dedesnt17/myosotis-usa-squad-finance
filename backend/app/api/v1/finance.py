"""Finance REST API (Phase D Step 1).

Owner-only for finance operations/detail per RBAC matrix. Management has no
finance permissions and will be denied by dependency (deny-by-default).

No AI/LLM endpoints. No historical import. No dummy data.
"""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api.authz import require_permission
from app.api.deps import get_current_session_and_user
from app.core.csrf import CSRF_PURPOSE_AUTHENTICATED, validate_origin_and_csrf
from app.core.database import get_db
from app.core.permissions import Permission
from app.models.identity import SessionRecord, User
from app.schemas.finance import (
    AccountBalanceOut,
    BalancesResponse,
    CashflowSummaryOut,
    CashflowSummaryResponse,
    ChartOfAccountCreate,
    ChartOfAccountOut,
    ChartOfAccountUpdate,
    FinancialTransactionOut,
    JournalEntryOut,
    JournalLineOut,
    JournalListResponse,
    PendingApprovalsResponse,
    TransactionActionRequest,
    TransactionApprovalListResponse,
    TransactionApprovalOut,
    TransactionDraftCreate,
    TransactionDraftUpdate,
    TransactionListResponse,
)
from app.services import finance_service, transaction_import

router = APIRouter(prefix="/api/v1/finance", tags=["finance"])


def _ctx(request: Request, current: tuple[SessionRecord, User]):
    _session, user = current
    corr = getattr(request.state, "correlation_id", None) or uuid4()
    request.state.correlation_id = corr
    return user, corr


def _csrf_for_authenticated_mutation(request: Request, current: tuple[SessionRecord, User]) -> None:
    session, _user = current
    validate_origin_and_csrf(
        request,
        expected_purpose=CSRF_PURPOSE_AUTHENTICATED,
        current_session_id=session.id,
    )


# --- Chart of Accounts ---

@router.get("/accounts", response_model=list[ChartOfAccountOut])
def list_accounts(
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    return finance_service.list_chart_of_accounts(db, actor=actor)


@router.post("/accounts", response_model=ChartOfAccountOut, status_code=status.HTTP_201_CREATED)
def create_account(
    payload: ChartOfAccountCreate,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_CONFIG_MANAGE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.create_chart_of_account(db, actor=actor, payload=payload.model_dump(), correlation_id=corr)


@router.get("/accounts/{account_id}", response_model=ChartOfAccountOut)
def get_account(
    account_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    return finance_service.get_chart_of_account(db, actor=actor, account_id=account_id)


@router.patch("/accounts/{account_id}", response_model=ChartOfAccountOut)
def update_account(
    account_id: UUID,
    payload: ChartOfAccountUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_CONFIG_MANAGE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.update_chart_of_account(
        db, actor=actor, account_id=account_id, payload=payload.model_dump(exclude_unset=True), correlation_id=corr
    )


# --- Transactions / drafts ---

@router.post("/transactions/import")
async def import_transactions(
    request: Request,
    commit: bool = Query(default=False),
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_DRAFT_CREATE)),
):
    """Body = isi file .xlsx. commit=false hanya pratinjau; commit=true membuat draft."""
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    data = bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data) > transaction_import.MAX_FILE_BYTES:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, "Ukuran file maksimal 2 MB.")
    try:
        return await run_in_threadpool(
            transaction_import.run_import, db, actor=actor, data=bytes(data), commit=commit, correlation_id=corr
        )
    except transaction_import.ImportFileError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None

@router.post("/transactions/drafts", response_model=FinancialTransactionOut, status_code=status.HTTP_201_CREATED)
def create_draft(
    payload: TransactionDraftCreate,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_DRAFT_CREATE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.create_transaction_draft(db, actor=actor, payload=payload.model_dump(), correlation_id=corr)


@router.get("/transactions", response_model=TransactionListResponse)
def list_transactions(
    request: Request,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    items = finance_service.list_transactions(db, actor=actor, status_filter=status_filter, limit=limit)
    return TransactionListResponse(items=items)


@router.get("/transactions/pending-approvals", response_model=PendingApprovalsResponse)
def list_pending_approvals(
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_APPROVE)),
):
    actor, _corr = _ctx(request, current)
    items = finance_service.list_pending_approvals(db, actor=actor)
    return PendingApprovalsResponse(items=items)

@router.get("/transactions/{tx_id}/approvals", response_model=TransactionApprovalListResponse)
def list_transaction_approvals(
    tx_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    items = finance_service.list_transaction_approvals(db, actor=actor, tx_id=tx_id)
    return TransactionApprovalListResponse(items=[TransactionApprovalOut.model_validate(i) for i in items])


@router.get("/transactions/{tx_id}", response_model=FinancialTransactionOut)
def get_transaction(
    tx_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    return finance_service.get_transaction(db, actor=actor, tx_id=tx_id)


@router.patch("/transactions/{tx_id}", response_model=FinancialTransactionOut)
def update_draft(
    tx_id: UUID,
    payload: TransactionDraftUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_DRAFT_UPDATE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.update_transaction_draft(
        db, actor=actor, tx_id=tx_id, payload=payload.model_dump(exclude_unset=True), correlation_id=corr
    )


@router.post("/transactions/{tx_id}/submit", response_model=FinancialTransactionOut)
def submit_for_approval(
    tx_id: UUID,
    payload: TransactionActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_DRAFT_UPDATE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.submit_transaction_for_approval(db, actor=actor, tx_id=tx_id, note=payload.note, correlation_id=corr)


@router.post("/transactions/{tx_id}/approve", response_model=FinancialTransactionOut)
def approve_transaction(
    tx_id: UUID,
    payload: TransactionActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_APPROVE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.approve_transaction(db, actor=actor, tx_id=tx_id, note=payload.note, correlation_id=corr)


@router.post("/transactions/{tx_id}/reject", response_model=FinancialTransactionOut)
def reject_transaction(
    tx_id: UUID,
    payload: TransactionActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_APPROVE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.reject_transaction(db, actor=actor, tx_id=tx_id, note=payload.note, correlation_id=corr)


@router.post("/transactions/{tx_id}/cancel", response_model=FinancialTransactionOut)
def cancel_transaction(
    tx_id: UUID,
    payload: TransactionActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_DRAFT_UPDATE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.cancel_transaction(db, actor=actor, tx_id=tx_id, note=payload.note, correlation_id=corr)


@router.post("/transactions/{tx_id}/post", response_model=FinancialTransactionOut)
def post_transaction(
    tx_id: UUID,
    payload: TransactionActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_POST)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    return finance_service.post_transaction(db, actor=actor, tx_id=tx_id, note=payload.note, correlation_id=corr)


@router.post("/transactions/{tx_id}/reverse", response_model=JournalEntryOut)
def reverse_transaction(
    tx_id: UUID,
    payload: TransactionActionRequest,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_REVERSE)),
):
    _csrf_for_authenticated_mutation(request, current)
    actor, corr = _ctx(request, current)
    reversal = finance_service.reverse_transaction(db, actor=actor, tx_id=tx_id, note=payload.note, correlation_id=corr)
    lines = finance_service.list_journal_lines(db, actor=actor, journal_entry_id=reversal.id)
    return JournalEntryOut.model_validate({
        "id": reversal.id, "entry_no": reversal.entry_no, "transaction_id": reversal.transaction_id,
        "reversal_of_journal_entry_id": reversal.reversal_of_journal_entry_id, "entry_date": reversal.entry_date,
        "description": reversal.description, "status": reversal.status, "posted_by_user_id": reversal.posted_by_user_id,
        "posted_at": reversal.posted_at, "source_type": reversal.source_type, "correlation_id": reversal.correlation_id,
        "created_at": reversal.created_at, "lines": lines,
    })


# --- Journals ---

@router.get("/journals", response_model=JournalListResponse)
def list_journals(
    request: Request,
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    entries = finance_service.list_journal_entries(db, actor=actor, limit=limit)
    items = []
    for e in entries:
        lines = finance_service.list_journal_lines(db, actor=actor, journal_entry_id=e.id)
        items.append(JournalEntryOut.model_validate({
            "id": e.id, "entry_no": e.entry_no, "transaction_id": e.transaction_id,
            "reversal_of_journal_entry_id": e.reversal_of_journal_entry_id, "entry_date": e.entry_date,
            "description": e.description, "status": e.status, "posted_by_user_id": e.posted_by_user_id,
            "posted_at": e.posted_at, "source_type": e.source_type, "correlation_id": e.correlation_id,
            "created_at": e.created_at, "lines": lines,
        }))
    return JournalListResponse(items=items)


@router.get("/journals/{journal_entry_id}", response_model=JournalEntryOut)
def get_journal(
    journal_entry_id: UUID,
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    e = finance_service.get_journal_entry(db, actor=actor, journal_entry_id=journal_entry_id)
    lines = finance_service.list_journal_lines(db, actor=actor, journal_entry_id=e.id)
    return JournalEntryOut.model_validate({
        "id": e.id, "entry_no": e.entry_no, "transaction_id": e.transaction_id,
        "reversal_of_journal_entry_id": e.reversal_of_journal_entry_id, "entry_date": e.entry_date,
        "description": e.description, "status": e.status, "posted_by_user_id": e.posted_by_user_id,
        "posted_at": e.posted_at, "source_type": e.source_type, "correlation_id": e.correlation_id,
        "created_at": e.created_at, "lines": lines,
    })


# --- Balances / cashflow ---

@router.get("/balances/accounts", response_model=BalancesResponse)
def get_balances(
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    from datetime import datetime, UTC
    items = [AccountBalanceOut(**row) for row in finance_service.compute_account_balances(db, actor=actor)]
    return BalancesResponse(as_of=datetime.now(UTC), items=items)


@router.get("/balances/cashflow-summary", response_model=CashflowSummaryResponse)
def get_cashflow_summary(
    request: Request,
    db: Session = Depends(get_db),
    current: tuple[SessionRecord, User] = Depends(get_current_session_and_user),
    _perm: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    actor, _corr = _ctx(request, current)
    from datetime import datetime, UTC
    summary = finance_service.compute_cashflow_summary(db, actor=actor)
    return CashflowSummaryResponse(
        as_of=datetime.now(UTC),
        summary=CashflowSummaryOut(**summary),
        notes=["Balances derived from posted journals only.", "Transfers are excluded from income/expense totals."],
    )

