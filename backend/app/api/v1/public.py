"""Ringkasan eksekutif tanpa login, dibuka lewat link rahasia. Hanya angka agregat."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.finance import ChartOfAccount, JournalEntry, JournalLine
from app.services import finance_report, finance_service

router = APIRouter(prefix="/api/v1/public", tags=["public"])

MIN_TOKEN_LENGTH = 32


def require_share_token(x_share_token: str = Header(default="")) -> None:
    expected = get_settings().executive_share_token.get_secret_value().strip()
    # Token kosong/terlalu pendek = fitur mati. 404 agar tidak membocorkan keberadaan fitur.
    if len(expected) < MIN_TOKEN_LENGTH or not secrets.compare_digest(x_share_token.encode(), expected.encode()):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link tidak berlaku.")


def monthly_series(rows) -> list[dict]:
    """rows: (bulan 'YYYY-MM', account_type, debit - credit). Maksimal 12 bulan terakhir."""
    months: dict[str, dict] = {}
    for month, account_type, net in rows:
        item = months.setdefault(month, {"month": month, "income": 0, "expense": 0})
        item[account_type] = -net if account_type == "income" else net
    return [{**m, "income": str(m["income"]), "expense": str(m["expense"])} for _, m in sorted(months.items())[-12:]]


@router.get("/summary", dependencies=[Depends(require_share_token)])
def public_summary(response: Response, db: Session = Depends(get_db)) -> dict:
    response.headers["Cache-Control"] = "no-store"
    summary = finance_service.compute_cashflow_summary_aggregate(db)
    month = func.to_char(JournalEntry.entry_date, "YYYY-MM")
    rows = db.execute(
        select(month, ChartOfAccount.account_type, func.sum(JournalLine.debit_amount - JournalLine.credit_amount))
        .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
        .join(ChartOfAccount, ChartOfAccount.id == JournalLine.account_id)
        .where(JournalEntry.status == "posted", ChartOfAccount.account_type.in_(("income", "expense")))
        .group_by(month, ChartOfAccount.account_type)
    ).all()
    keys = ("total_cash_and_cash_equivalents", "cash_on_hand", "bank_balance", "accounts_receivable",
            "accounts_payable", "total_income", "total_expense", "net_cashflow")
    return {
        "as_of": finance_report.today_jakarta().isoformat(),
        **{key: str(summary[key]) for key in keys},
        "monthly": monthly_series(rows),
    }
