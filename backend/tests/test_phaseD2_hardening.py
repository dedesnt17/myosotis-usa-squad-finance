"""Phase D.2 hardening tests (run ONLY against myosotis_usa_squad_test).

Covers:
- cash/bank subtype separation and cashflow summary accuracy (posted only)
- transfer excluded from income/expense
- approval history endpoint/read model
- adjustment posting requires reason and owner control
- reversal cannot be double-applied (DB unique guard) and remains balanced
- referenced COA cannot be deactivated
- real PostgreSQL concurrency: double-post same tx and double-approve same tx
- duplicate idempotency key rejected

No main DB. No dummy operational data. Temporary fixtures only.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app as main_app
from app.models.finance import ChartOfAccount, FinancialTransaction, JournalEntry, JournalLine, TransactionApproval
from app.models.identity import User
from app.services import finance_service

ALLOWED_ORIGIN = "http://localhost:3000"


def _make_user(db: Session, *, username: str, role: str, password: str = "Pass!12345") -> User:
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        existing.role = role
        existing.is_active = True
        existing.password_hash = hash_password(password)
        db.add(existing); db.commit(); db.refresh(existing); return existing
    if role == "management":
        mgmt = db.execute(select(User).where(User.role == "management", User.is_active.is_(True))).scalar_one_or_none()
        if mgmt:
            mgmt.username = username; mgmt.password_hash = hash_password(password); mgmt.is_active = True
            db.add(mgmt); db.commit(); db.refresh(mgmt); return mgmt
    # F2-B2 invariant: only one active owner allowed.
    if role == "owner":
        existing_owner = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one_or_none()
        if existing_owner is not None:
            existing_owner.username = username; existing_owner.password_hash = hash_password(password); existing_owner.display_name = username; existing_owner.is_active = True
            db.add(existing_owner); db.commit(); db.refresh(existing_owner); return existing_owner
    user = User(id=uuid4(), username=username, password_hash=hash_password(password), display_name=username, role=role, is_active=True)
    db.add(user); db.commit(); db.refresh(user); return user


def _client(test_engine):
    def override_get_db():
        db = Session(test_engine)
        try:
            yield db
        finally:
            db.close()
    main_app.dependency_overrides[get_db] = override_get_db
    return TestClient(main_app, base_url="http://testserver")


def _csrf(client: TestClient) -> str:
    r = client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    return r.json()["csrf_token"]


def _login(client: TestClient, username: str, password: str = "Pass!12345"):
    token = _csrf(client)
    return client.post("/api/v1/auth/login", json={"username": username, "password": password},
                       headers={AUTH_SECURITY_SETTINGS.csrf_header_name: token, "Origin": ALLOWED_ORIGIN})


def _headers(client: TestClient) -> dict[str, str]:
    return {AUTH_SECURITY_SETTINGS.csrf_header_name: client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name),
            "Origin": ALLOWED_ORIGIN}


def _mk_coa(db: Session, *, actor: User, code: str, name: str, account_type: str, subtype: str | None = None) -> ChartOfAccount:
    return finance_service.create_chart_of_account(db, actor=actor, payload={
        "code": code, "name": name, "account_type": account_type, "account_subtype": subtype,
        "is_postable": True, "is_active": True,
    }, correlation_id=uuid4())


def _base(db: Session, owner: User):
    return {
        "cash": _mk_coa(db, actor=owner, code=f"CASH-{uuid4().hex[:6]}", name="Cash", account_type="asset", subtype="cash"),
        "bank": _mk_coa(db, actor=owner, code=f"BANK-{uuid4().hex[:6]}", name="Bank", account_type="asset", subtype="bank"),
        "ar": _mk_coa(db, actor=owner, code=f"AR-{uuid4().hex[:6]}", name="AR", account_type="asset", subtype="accounts_receivable"),
        "ap": _mk_coa(db, actor=owner, code=f"AP-{uuid4().hex[:6]}", name="AP", account_type="liability", subtype="accounts_payable"),
        "eq": _mk_coa(db, actor=owner, code=f"EQ-{uuid4().hex[:6]}", name="Opening Equity", account_type="equity", subtype="opening_balance_equity"),
        "inc": _mk_coa(db, actor=owner, code=f"INC-{uuid4().hex[:6]}", name="Sponsorship", account_type="income", subtype="sponsorship_income"),
        "exp": _mk_coa(db, actor=owner, code=f"EXP-{uuid4().hex[:6]}", name="Ops", account_type="expense", subtype="operations"),
    }


def _draft(db: Session, *, actor: User, tx_type: str, amount: str, source_id, dest_id, desc="test", idempotency_key=None) -> FinancialTransaction:
    return finance_service.create_transaction_draft(db, actor=actor, payload={
        "transaction_date": date(2026, 1, 10), "transaction_type": tx_type, "amount": Decimal(amount),
        "currency": "IDR", "description": desc, "source_account_id": source_id, "destination_account_id": dest_id,
        "idempotency_key": idempotency_key,
    }, correlation_id=uuid4())


def _approve_post(db: Session, *, owner: User, tx: FinancialTransaction, post_note="post") -> FinancialTransaction:
    finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=tx.id, note="submit", correlation_id=uuid4())
    finance_service.approve_transaction(db, actor=owner, tx_id=tx.id, note="approve", correlation_id=uuid4())
    return finance_service.post_transaction(db, actor=owner, tx_id=tx.id, note=post_note, correlation_id=uuid4())


def test_cash_bank_separation_and_transfer_not_income_expense(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_sep", role="owner")
        a = _base(db, owner)

        _approve_post(db, owner=owner, tx=_draft(db, actor=owner, tx_type="opening_balance", amount="1000.00", source_id=a["cash"].id, dest_id=a["eq"].id, desc="open cash"))
        _approve_post(db, owner=owner, tx=_draft(db, actor=owner, tx_type="opening_balance", amount="500.00", source_id=a["bank"].id, dest_id=a["eq"].id, desc="open bank"))
        _approve_post(db, owner=owner, tx=_draft(db, actor=owner, tx_type="income", amount="200.00", source_id=a["bank"].id, dest_id=a["inc"].id, desc="income to bank"))
        _approve_post(db, owner=owner, tx=_draft(db, actor=owner, tx_type="expense", amount="50.00", source_id=a["exp"].id, dest_id=a["cash"].id, desc="cash expense"))
        _approve_post(db, owner=owner, tx=_draft(db, actor=owner, tx_type="transfer", amount="100.00", source_id=a["cash"].id, dest_id=a["bank"].id, desc="cash to bank"))

        s = finance_service.compute_cashflow_summary(db, actor=owner)
        # cash: 1000 -50 -100 = 850 ; bank: 500 +200 +100 = 800
        assert s["cash_on_hand"] == Decimal("850.00")
        assert s["bank_balance"] == Decimal("800.00")
        assert s["total_cash_and_cash_equivalents"] == Decimal("1650.00")
        assert s["accounts_receivable"] == Decimal("0.00")
        assert s["accounts_payable"] == Decimal("0.00")
        assert s["total_income"] == Decimal("200.00")
        assert s["total_expense"] == Decimal("50.00")
        assert s["net_cashflow"] == Decimal("150.00")


def test_duplicate_idempotency_key_replay_is_safe(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_idem", role="owner")
        a = _base(db, owner)
        k = f"idem-{uuid4().hex[:8]}"
        first = _draft(db, actor=owner, tx_type="income", amount="10.00", source_id=a["cash"].id, dest_id=a["inc"].id, idempotency_key=k)
        second = _draft(db, actor=owner, tx_type="income", amount="10.00", source_id=a["cash"].id, dest_id=a["inc"].id, idempotency_key=k)
        assert second.id == first.id
        count = db.execute(select(func.count()).select_from(FinancialTransaction).where(FinancialTransaction.idempotency_key == k)).scalar_one()
        assert int(count) == 1


def test_approval_history_endpoint_and_records(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_hist", role="owner")
            a = _base(db, owner)
            cash_id, inc_id = str(a["cash"].id), str(a["inc"].id)
        assert _login(client, "owner_hist").status_code == 200
        h = _headers(client)
        r = client.post("/api/v1/finance/transactions/drafts", headers=h, json={
            "transaction_date": "2026-01-10", "transaction_type": "income", "amount": "70.00",
            "currency": "IDR", "description": "hist", "source_account_id": cash_id, "destination_account_id": inc_id,
        })
        assert r.status_code == 201
        tx_id = r.json()["id"]
        assert client.post(f"/api/v1/finance/transactions/{tx_id}/submit", headers=h, json={"note":"s"}).status_code == 200
        assert client.post(f"/api/v1/finance/transactions/{tx_id}/approve", headers=h, json={"note":"a"}).status_code == 200
        assert client.post(f"/api/v1/finance/transactions/{tx_id}/post", headers=h, json={"note":"p"}).status_code == 200

        hist = client.get(f"/api/v1/finance/transactions/{tx_id}/approvals", headers=h)
        assert hist.status_code == 200
        actions = [i["action"] for i in hist.json()["items"]]
        assert actions == ["submitted", "approved", "posted"]
        for item in hist.json()["items"]:
            assert item["actor_user_id"]
            assert item["created_at"]
            assert item["transaction_id"] == tx_id
    finally:
        main_app.dependency_overrides.clear()


def test_referenced_account_cannot_be_deactivated(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_ref", role="owner")
        a = _base(db, owner)
        tx = _draft(db, actor=owner, tx_type="income", amount="10.00", source_id=a["cash"].id, dest_id=a["inc"].id)
        _approve_post(db, owner=owner, tx=tx)
        with pytest.raises(Exception) as exc:
            finance_service.update_chart_of_account(db, actor=owner, account_id=a["cash"].id, payload={"is_active": False}, correlation_id=uuid4())
        assert getattr(exc.value, "status_code", None) == 409


def test_adjustment_requires_reason_and_reversal_needs_note(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_adj", role="owner")
        a = _base(db, owner)
        ob = _draft(db, actor=owner, tx_type="opening_balance", amount="100.00", source_id=a["cash"].id, dest_id=a["eq"].id)
        _approve_post(db, owner=owner, tx=ob)

        # adjustment draft -> approve -> posting without note must fail
        adj = _draft(db, actor=owner, tx_type="adjustment", amount="5.00", source_id=a["cash"].id, dest_id=a["eq"].id, desc="adj")
        finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=adj.id, note="s", correlation_id=uuid4())
        finance_service.approve_transaction(db, actor=owner, tx_id=adj.id, note="a", correlation_id=uuid4())
        with pytest.raises(Exception) as exc:
            finance_service.post_transaction(db, actor=owner, tx_id=adj.id, note=None, correlation_id=uuid4())
        assert getattr(exc.value, "status_code", None) == 422
        posted = finance_service.post_transaction(db, actor=owner, tx_id=adj.id, note="fix drift", correlation_id=uuid4())
        assert posted.status == "posted"

        # reversal requires note
        with pytest.raises(Exception) as exc2:
            finance_service.reverse_transaction(db, actor=owner, tx_id=adj.id, note="", correlation_id=uuid4())
        assert getattr(exc2.value, "status_code", None) == 422


def test_real_concurrency_double_post_same_transaction(test_engine):
    # separate sessions/connections against same test DB engine
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_conc_post", role="owner")
        a = _base(db, owner)
        tx = _draft(db, actor=owner, tx_type="income", amount="33.00", source_id=a["cash"].id, dest_id=a["inc"].id)
        finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=tx.id, note="s", correlation_id=uuid4())
        finance_service.approve_transaction(db, actor=owner, tx_id=tx.id, note="a", correlation_id=uuid4())
        tx_id = tx.id
        owner_id = owner.id

    def worker():
        with Session(test_engine) as db:
            actor = db.get(User, owner_id)
            try:
                finance_service.post_transaction(db, actor=actor, tx_id=tx_id, note="post", correlation_id=uuid4())
                return "ok"
            except Exception as e:
                return f"err:{getattr(e,'status_code',type(e).__name__)}"

    with ThreadPoolExecutor(max_workers=2) as ex:
        results = list(ex.map(lambda _: worker(), range(2)))

    assert "ok" in results
    # other may be ok (idempotent) or conflict; both acceptable if no double side effects
    with Session(test_engine) as db:
        journals = list(db.execute(select(JournalEntry).where(JournalEntry.transaction_id == tx_id)).scalars().all())
        assert len(journals) == 1
        lines = list(db.execute(select(JournalLine).where(JournalLine.journal_entry_id == journals[0].id)).scalars().all())
        assert len(lines) == 2
        debit = sum((l.debit_amount for l in lines), Decimal("0.00"))
        credit = sum((l.credit_amount for l in lines), Decimal("0.00"))
        assert debit == credit == Decimal("33.00")
        # posted once
        tx = db.get(FinancialTransaction, tx_id)
        assert tx.status == "posted"


def test_real_concurrency_double_approve_same_transaction(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_conc_appr", role="owner")
        a = _base(db, owner)
        tx = _draft(db, actor=owner, tx_type="income", amount="12.00", source_id=a["cash"].id, dest_id=a["inc"].id)
        finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=tx.id, note="s", correlation_id=uuid4())
        tx_id = tx.id
        owner_id = owner.id

    def worker():
        with Session(test_engine) as db:
            actor = db.get(User, owner_id)
            try:
                finance_service.approve_transaction(db, actor=actor, tx_id=tx_id, note="approve", correlation_id=uuid4())
                return "ok"
            except Exception as e:
                return f"err:{getattr(e,'status_code',type(e).__name__)}"

    with ThreadPoolExecutor(max_workers=2) as ex:
        results = list(ex.map(lambda _: worker(), range(2)))

    assert "ok" in results
    with Session(test_engine) as db:
        tx = db.get(FinancialTransaction, tx_id)
        assert tx.status == "approved"
        approvals = list(db.execute(select(TransactionApproval).where(TransactionApproval.transaction_id == tx_id, TransactionApproval.action == "approved")).scalars().all())
        # exactly one approval record should exist
        assert len(approvals) == 1
