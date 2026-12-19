"""Dashboard endpoints (Phase C minimal, RBAC-protected).

Returns aggregate-only data. No fake financial numbers. No transaction details.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.authz import require_permission
from app.core.database import get_db
from app.core.permissions import Permission
from app.models.finance import FinancialTransaction
from app.services import finance_service

router = APIRouter(prefix="/api/v1/dashboard", tags=["dashboard"])


def _money_widget(value):
    # value is Decimal or number
    return {"status": "ok", "value": str(value), "currency": "IDR"}


@router.get("/executive")
def executive_dashboard(
    db: Session = Depends(get_db),
    _actor=Depends(require_permission(Permission.DASHBOARD_EXECUTIVE_READ)),
) -> dict:
    # Aggregate-only. Derived from POSTED journals only. No transaction details.
    summary = finance_service.compute_cashflow_summary_aggregate(db)
    pending_count = db.execute(
        select(func.count()).select_from(FinancialTransaction).where(FinancialTransaction.status == "pending_approval")
    ).scalar_one()

    return {
        "status": "ok",
        "dashboard": "executive",
        "access": "aggregate_read_only",
        "widgets": {
            "total_saldo": _money_widget(summary["total_cash_and_cash_equivalents"]),
            "total_cash_on_hand": _money_widget(summary["cash_on_hand"]),
            "total_bank_balance": _money_widget(summary["bank_balance"]),
            "total_cash_and_cash_equivalents": _money_widget(summary["total_cash_and_cash_equivalents"]),
            "accounts_receivable": _money_widget(summary["accounts_receivable"]),
            "accounts_payable": _money_widget(summary["accounts_payable"]),
            "pemasukan": _money_widget(summary["total_income"]),
            "pengeluaran": _money_widget(summary["total_expense"]),
            "kewajiban": _money_widget(summary["accounts_payable"]),
            "cashflow": _money_widget(summary["net_cashflow"]),
            "budget_vs_actual": {"status": "empty", "items": []},
            "ai_team_status": {"status": "empty", "items": []},
            "pending_approvals": {"status": "ok", "count": int(pending_count), "items": []},
            "recent_activities": {"status": "empty", "items": []},
        },
        "notes": [
            "Angka finansial berasal dari jurnal posted (ledger) saja.",
            "Draft/pending/approved belum memengaruhi saldo.",
            "Tidak ada data dummy/historis.",
        ],
    }
