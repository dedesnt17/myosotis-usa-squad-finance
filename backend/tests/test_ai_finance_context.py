from decimal import Decimal

import pytest

from app.services import ai_finance_context, finance_service

pytestmark = pytest.mark.no_db


def test_context_uses_backend_figures_and_hides_transaction_details(monkeypatch):
    summary = {key: Decimal("0.00") for key, _ in ai_finance_context._SUMMARY_LABELS}
    summary["bank_balance"] = Decimal("44500000.00")
    balances = [{"code": "D-1002", "name": "Bank Operasional", "account_type": "asset", "balance": Decimal("44500000.00")}]
    monkeypatch.setattr(finance_service, "compute_cashflow_summary", lambda db, actor: summary)
    monkeypatch.setattr(finance_service, "compute_account_balances", lambda db, actor: balances)

    text = ai_finance_context.build_finance_context(None, actor=None)

    assert "Saldo bank: 44500000.00" in text
    assert "D-1002 Bank Operasional (asset): 44500000.00" in text
    assert "counterparty" not in text


def test_context_requires_finance_read_permission():
    class Management:
        role = "management"
        is_active = True

    with pytest.raises(Exception) as err:
        ai_finance_context.build_finance_context(None, actor=Management())
    assert getattr(err.value, "status_code", None) == 403
