"""Phase D Finance Core tests (run ONLY against myosotis_usa_squad_test).

Covers:
- COA validation
- Income/expense/transfer journal balancing
- Posted-only balances; drafts do not affect balances
- Owner approval flow; management denied
- Char cannot approve/post (service-level agent policy)
- Double posting prevention + idempotency
- Reversal + audit trail
- Invalid amount/account
- Rollback on posting failure (DB trigger/constraint)
- Immutability of posted journals/lines

No main DB. No historical/dummy operational data. All data is temporary test fixture.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.agent_permissions import AgentAction, AgentDataScope
from app.core.database import get_db
from app.core.permissions import Permission
from app.core.security import hash_password
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app as main_app
from app.models.finance import ChartOfAccount, FinancialTransaction, JournalEntry, JournalLine, TransactionApproval
from app.models.identity import AuditLog, User
from app.services import finance_service
from app.services.authorization_service import AuthorizationError, authorize_agent_action

ALLOWED_ORIGIN = "http://localhost:3000"


def _make_user(db: Session, *, username: str, role: str, password: str = "Pass!12345") -> User:
    existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if existing:
        existing.role = role
        existing.is_active = True
        existing.password_hash = hash_password(password)
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return existing
    if role == "management":
        mgmt = db.execute(select(User).where(User.role == "management", User.is_active.is_(True))).scalar_one_or_none()
        if mgmt:
            mgmt.username = username
            mgmt.password_hash = hash_password(password)
            mgmt.is_active = True
            db.add(mgmt)
            db.commit()
            db.refresh(mgmt)
            return mgmt
    # F2-B2 invariant: only one active owner allowed.
    if role == "owner":
        existing_owner = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one_or_none()
        if existing_owner is not None:
            existing_owner.username = username
            existing_owner.password_hash = hash_password(password)
            existing_owner.display_name = username
            existing_owner.role = "owner"
            existing_owner.is_active = True
            db.add(existing_owner)
            db.commit()
            db.refresh(existing_owner)
            return existing_owner
    user = User(id=uuid4(), username=username, password_hash=hash_password(password), display_name=username, role=role, is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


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


def _mk_coa(db: Session, *, actor: User, code: str, name: str, account_type: str, normal_balance: str | None = None, account_subtype: str | None = None, cashflow_category: str | None = None) -> ChartOfAccount:
    payload = {"code": code, "name": name, "account_type": account_type, "normal_balance": normal_balance,
               "account_subtype": account_subtype, "cashflow_category": cashflow_category,
               "is_postable": True, "is_active": True}
    return finance_service.create_chart_of_account(db, actor=actor, payload=payload, correlation_id=uuid4())


def _base_accounts(db: Session, owner: User):
    cash = _mk_coa(db, actor=owner, code=f"1000-{uuid4().hex[:6]}", name="Cash", account_type="asset", account_subtype="cash")
    bank = _mk_coa(db, actor=owner, code=f"1100-{uuid4().hex[:6]}", name="Bank", account_type="asset", account_subtype="bank")
    income = _mk_coa(db, actor=owner, code=f"4000-{uuid4().hex[:6]}", name="Revenue", account_type="income", account_subtype="other_income")
    expense = _mk_coa(db, actor=owner, code=f"5000-{uuid4().hex[:6]}", name="Expense", account_type="expense", account_subtype="operations")
    equity = _mk_coa(db, actor=owner, code=f"3000-{uuid4().hex[:6]}", name="Opening Equity", account_type="equity", account_subtype="opening_balance_equity")
    ar = _mk_coa(db, actor=owner, code=f"1200-{uuid4().hex[:6]}", name="Accounts Receivable", account_type="asset", account_subtype="accounts_receivable")
    ap = _mk_coa(db, actor=owner, code=f"2000-{uuid4().hex[:6]}", name="Accounts Payable", account_type="liability", account_subtype="accounts_payable")
    return {"cash": cash, "bank": bank, "income": income, "expense": expense, "equity": equity, "ar": ar, "ap": ap}


def _draft(db: Session, *, actor: User, tx_type: str, amount: str, source_id, dest_id, desc="test") -> FinancialTransaction:
    return finance_service.create_transaction_draft(db, actor=actor, payload={
        "transaction_date": date(2026, 1, 10), "transaction_type": tx_type, "amount": Decimal(amount),
        "currency": "IDR", "description": desc, "source_account_id": source_id, "destination_account_id": dest_id,
    }, correlation_id=uuid4())


def _approve_and_post(db: Session, *, owner: User, tx: FinancialTransaction) -> FinancialTransaction:
    finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=tx.id, note="submit", correlation_id=uuid4())
    finance_service.approve_transaction(db, actor=owner, tx_id=tx.id, note="approve", correlation_id=uuid4())
    return finance_service.post_transaction(db, actor=owner, tx_id=tx.id, note="post", correlation_id=uuid4())


# ------------------- COA -------------------

def test_coa_create_and_validation(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_coa", role="owner")
        coa = _mk_coa(db, actor=owner, code="1000", name="Cash", account_type="asset")
        assert coa.code == "1000"
        assert coa.normal_balance == "debit"
        # duplicate code
        with pytest.raises(Exception) as exc:
            _mk_coa(db, actor=owner, code="1000", name="Cash2", account_type="asset")
        assert getattr(exc.value, "status_code", None) == 409
        # normal balance mismatch
        with pytest.raises(Exception) as exc2:
            finance_service.create_chart_of_account(db, actor=owner, payload={
                "code": "2000", "name": "Bad", "account_type": "asset", "normal_balance": "credit",
                "is_postable": True, "is_active": True,
            }, correlation_id=uuid4())
        assert getattr(exc2.value, "status_code", None) == 422


# ------------------- income/expense/transfer balancing -------------------

def test_income_expense_transfer_journals_balanced_and_balances_correct(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_bal", role="owner")
        a = _base_accounts(db, owner)

        # opening balance: Dr Asset(cash) Cr Equity
        ob = _draft(db, actor=owner, tx_type="opening_balance", amount="1000.00", source_id=a["cash"].id, dest_id=a["equity"].id, desc="open")
        _approve_and_post(db, owner=owner, tx=ob)

        # income: Dr Cash Cr Revenue
        inc = _draft(db, actor=owner, tx_type="income", amount="500.00", source_id=a["cash"].id, dest_id=a["income"].id, desc="income")
        _approve_and_post(db, owner=owner, tx=inc)

        # expense: Dr Expense Cr Cash
        exp = _draft(db, actor=owner, tx_type="expense", amount="200.00", source_id=a["expense"].id, dest_id=a["cash"].id, desc="expense")
        _approve_and_post(db, owner=owner, tx=exp)

        # transfer: Dr Bank Cr Cash (asset->asset) - must NOT count as income/expense
        tr = _draft(db, actor=owner, tx_type="transfer", amount="100.00", source_id=a["cash"].id, dest_id=a["bank"].id, desc="transfer")
        _approve_and_post(db, owner=owner, tx=tr)

        # verify all journals for this fixture are balanced
        tx_ids = [ob.id, inc.id, exp.id, tr.id]
        entries = list(db.execute(select(JournalEntry).where(JournalEntry.transaction_id.in_(tx_ids))).scalars().all())
        assert len(entries) == 4
        for e in entries:
            lines = list(db.execute(select(JournalLine).where(JournalLine.journal_entry_id == e.id)).scalars().all())
            debit = sum((l.debit_amount for l in lines), Decimal("0.00"))
            credit = sum((l.credit_amount for l in lines), Decimal("0.00"))
            assert debit == credit
            assert debit > 0

        balances = {b["code"]: b for b in finance_service.compute_account_balances(db, actor=owner)}
        assert balances[a["cash"].code]["balance"] == Decimal("1200.00")  # cash: +1000 +500 -200 -100
        assert balances[a["bank"].code]["balance"] == Decimal("100.00")   # bank: +100
        assert balances[a["income"].code]["balance"] == Decimal("500.00")   # income
        assert balances[a["expense"].code]["balance"] == Decimal("200.00")   # expense
        assert balances[a["equity"].code]["balance"] == Decimal("1000.00")  # equity

        # summary is global posted-journal based; verify via account balances for this fixture
        total_cash = balances[a["cash"].code]["balance"] + balances[a["bank"].code]["balance"]
        assert total_cash == Decimal("1300.00")
        assert balances[a["income"].code]["balance"] - balances[a["expense"].code]["balance"] == Decimal("300.00")


# ------------------- draft does not affect balances; posted only -------------------

def test_draft_pending_approved_do_not_affect_balances(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_draftbal", role="owner")
        a = _base_accounts(db, owner)
        # posted opening
        ob = _draft(db, actor=owner, tx_type="opening_balance", amount="100.00", source_id=a["cash"].id, dest_id=a["equity"].id)
        _approve_and_post(db, owner=owner, tx=ob)
        def snap():
            bals = {b["code"]: b["balance"] for b in finance_service.compute_account_balances(db, actor=owner)}
            return bals[a["cash"].code], bals[a["income"].code]
        before = snap()

        # draft
        d = _draft(db, actor=owner, tx_type="income", amount="999.00", source_id=a["cash"].id, dest_id=a["income"].id, desc="draft")
        assert snap() == before

        # pending
        finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=d.id, note="s", correlation_id=uuid4())
        assert snap() == before

        # approved
        finance_service.approve_transaction(db, actor=owner, tx_id=d.id, note="a", correlation_id=uuid4())
        assert snap() == before

        # posted -> changes (only these fixture accounts)
        finance_service.post_transaction(db, actor=owner, tx_id=d.id, note="p", correlation_id=uuid4())
        after = snap()
        assert after[0] == before[0] + Decimal("999.00")
        assert after[1] == before[1] + Decimal("999.00")

# ------------------- approval / RBAC -------------------

def test_management_denied_finance_endpoints(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_rbac_f", role="owner")
            _make_user(db, username="mgmt_rbac_f", role="management")
            a = _base_accounts(db, owner)
            cash_id, income_id = str(a["cash"].id), str(a["income"].id)
        # login as management
        login = _login(client, "mgmt_rbac_f")
        assert login.status_code == 200
        h = _headers(client)
        # list accounts
        r = client.get("/api/v1/finance/accounts", headers=h)
        assert r.status_code == 403
        # create draft
        r2 = client.post("/api/v1/finance/transactions/drafts", headers=h, json={
            "transaction_date": "2026-01-10", "transaction_type": "income", "amount": "10.00",
            "currency": "IDR", "description": "x", "source_account_id": cash_id, "destination_account_id": income_id
        })
        assert r2.status_code == 403
        # balances
        r3 = client.get("/api/v1/finance/balances/accounts", headers=h)
        assert r3.status_code == 403
    finally:
        main_app.dependency_overrides.clear()


def test_owner_approval_flow_and_pending_list(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_flow", role="owner")
            a = _base_accounts(db, owner)
            cash_id, income_id = str(a["cash"].id), str(a["income"].id)
        assert _login(client, "owner_flow").status_code == 200
        h = _headers(client)
        # create draft
        r = client.post("/api/v1/finance/transactions/drafts", headers=h, json={
            "transaction_date": "2026-01-10", "transaction_type": "income", "amount": "50.00",
            "currency": "IDR", "description": "income", "source_account_id": cash_id, "destination_account_id": income_id
        })
        assert r.status_code == 201
        tx = r.json()
        assert tx["status"] == "draft"
        tx_id = tx["id"]

        # submit
        r2 = client.post(f"/api/v1/finance/transactions/{tx_id}/submit", headers=h, json={"note": "pls"})
        assert r2.status_code == 200
        assert r2.json()["status"] == "pending_approval"

        # pending list
        rp = client.get("/api/v1/finance/transactions/pending-approvals", headers=h)
        assert rp.status_code == 200
        assert any(i["id"] == tx_id for i in rp.json()["items"])

        # approve
        r3 = client.post(f"/api/v1/finance/transactions/{tx_id}/approve", headers=h, json={"note": "ok"})
        assert r3.status_code == 200
        assert r3.json()["status"] == "approved"

        # post
        r4 = client.post(f"/api/v1/finance/transactions/{tx_id}/post", headers=h, json={"note": "posted"})
        assert r4.status_code == 200
        assert r4.json()["status"] == "posted"
        assert r4.json()["posted_at"] is not None
    finally:
        main_app.dependency_overrides.clear()


# ------------------- Char agent policy (service-level) -------------------

def test_char_cannot_approve_post_reverse_but_can_draft_actions(test_engine):
    with Session(test_engine) as db:
        # seed agents for policy checks
        # (agents may exist from migration seed; ensure present)
        from app.models.identity import Agent
        for key, scope in [("ran","content_draft_only"),("char","finance_draft_only"),("racha","finance_readonly")]:
            row = db.execute(select(Agent).where(Agent.key==key)).scalar_one_or_none()
            if row is None:
                db.add(Agent(id=uuid4(), key=key, display_name=key, role_description=key, access_scope=scope, is_active=True))
        db.commit()

        # Char allowed draft create/update/read
        authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_DRAFT_CREATE)
        authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_DRAFT_UPDATE)
        authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_DRAFT_READ)
        # Char denied approve/post/reverse/ledger/config
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_APPROVE)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_POST)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_REVERSE)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_LEDGER_WRITE)
        with pytest.raises(AuthorizationError):
            authorize_agent_action(db, agent_key="char", action=AgentAction.FINANCE_CONFIG_CHANGE)


# ------------------- double posting / idempotency -------------------

def test_double_posting_prevented_and_idempotent(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_double", role="owner")
        a = _base_accounts(db, owner)
        tx = _draft(db, actor=owner, tx_type="income", amount="10.00", source_id=a["cash"].id, dest_id=a["income"].id)
        finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=tx.id, note="s", correlation_id=uuid4())
        finance_service.approve_transaction(db, actor=owner, tx_id=tx.id, note="a", correlation_id=uuid4())
        first = finance_service.post_transaction(db, actor=owner, tx_id=tx.id, note="p1", correlation_id=uuid4())
        assert first.status == "posted"
        # second post should be idempotent (no new journal)
        second = finance_service.post_transaction(db, actor=owner, tx_id=tx.id, note="p2", correlation_id=uuid4())
        assert second.status == "posted"
        journals = list(db.execute(select(JournalEntry).where(JournalEntry.transaction_id == tx.id)).scalars().all())
        assert len(journals) == 1
        lines = list(db.execute(select(JournalLine).where(JournalLine.journal_entry_id == journals[0].id)).scalars().all())
        assert len(lines) == 2


# ------------------- reversal + audit trail -------------------

def test_reversal_creates_balanced_counter_journal_and_audits(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_rev", role="owner")
        a = _base_accounts(db, owner)
        ob = _draft(db, actor=owner, tx_type="opening_balance", amount="100.00", source_id=a["cash"].id, dest_id=a["equity"].id)
        _approve_and_post(db, owner=owner, tx=ob)

        inc = _draft(db, actor=owner, tx_type="income", amount="40.00", source_id=a["cash"].id, dest_id=a["income"].id)
        _approve_and_post(db, owner=owner, tx=inc)

        bals_before = {b["code"]: b["balance"] for b in finance_service.compute_account_balances(db, actor=owner)}
        assert bals_before[a["cash"].code] == Decimal("140.00")
        assert bals_before[a["income"].code] == Decimal("40.00")

        original = db.execute(select(JournalEntry).where(JournalEntry.transaction_id == inc.id)).scalar_one()
        reversal = finance_service.reverse_transaction(db, actor=owner, tx_id=inc.id, note="mistake", correlation_id=uuid4())
        assert reversal.reversal_of_journal_entry_id == original.id
        assert reversal.transaction_id is None

        rev_lines = list(db.execute(select(JournalLine).where(JournalLine.journal_entry_id == reversal.id).order_by(JournalLine.line_no.asc())).scalars().all())
        orig_lines = list(db.execute(select(JournalLine).where(JournalLine.journal_entry_id == original.id).order_by(JournalLine.line_no.asc())).scalars().all())
        assert len(rev_lines) == len(orig_lines) == 2
        # swapped
        for o, r in zip(orig_lines, rev_lines):
            assert o.account_id == r.account_id
            assert o.debit_amount == r.credit_amount
            assert o.credit_amount == r.debit_amount

        bals_after = {b["code"]: b["balance"] for b in finance_service.compute_account_balances(db, actor=owner)}
        # reversal neutralizes effect for fixture accounts
        assert bals_after[a["cash"].code] == Decimal("100.00")
        assert bals_after[a["income"].code] == Decimal("0.00")

        # cannot reverse twice
        with pytest.raises(Exception) as exc:
            finance_service.reverse_transaction(db, actor=owner, tx_id=inc.id, note="again", correlation_id=uuid4())
        assert getattr(exc.value, "status_code", None) == 409

        # audit trail exists
        actions = list(db.execute(select(AuditLog.action).where(AuditLog.entity_type.in_(["financial_transaction", "journal_entry"])) ).scalars().all())
        assert "finance.tx.reversed" in actions
        assert "finance.journal.reversal_posted" in actions


# ------------------- invalid amount/account & rollback -------------------

def test_invalid_amount_and_account_rejected(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_invalid", role="owner")
        a = _base_accounts(db, owner)
        # negative/zero
        with pytest.raises(Exception) as exc:
            _draft(db, actor=owner, tx_type="income", amount="0.00", source_id=a["cash"].id, dest_id=a["income"].id)
        assert getattr(exc.value, "status_code", None) in (400, 422)
        with pytest.raises(Exception) as exc2:
            _draft(db, actor=owner, tx_type="income", amount="-1.00", source_id=a["cash"].id, dest_id=a["income"].id)
        assert getattr(exc2.value, "status_code", None) in (400, 422)

        # invalid account type pairing (income requires asset source + income dest)
        with pytest.raises(Exception) as exc3:
            _draft(db, actor=owner, tx_type="income", amount="10.00", source_id=a["expense"].id, dest_id=a["income"].id)
        assert getattr(exc3.value, "status_code", None) == 422


def test_posting_failure_rolls_back_atomically(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_rollback", role="owner")
        a = _base_accounts(db, owner)
        tx = _draft(db, actor=owner, tx_type="income", amount="10.00", source_id=a["cash"].id, dest_id=a["income"].id)
        finance_service.submit_transaction_for_approval(db, actor=owner, tx_id=tx.id, note="s", correlation_id=uuid4())
        finance_service.approve_transaction(db, actor=owner, tx_id=tx.id, note="a", correlation_id=uuid4())

        # Force failure: make destination account inactive after approval but before posting validation?
        # posting revalidates accounts and should reject without partial writes.
        a["income"].is_active = False
        db.add(a["income"])
        db.commit()

        with pytest.raises(Exception) as exc:
            finance_service.post_transaction(db, actor=owner, tx_id=tx.id, note="p", correlation_id=uuid4())
        assert getattr(exc.value, "status_code", None) == 422

        # no journal rows, tx not posted
        tx2 = db.get(FinancialTransaction, tx.id)
        assert tx2.status == "approved"
        je_count = db.execute(select(func.count()).select_from(JournalEntry).where(JournalEntry.transaction_id == tx.id)).scalar_one()
        assert int(je_count) == 0


# ------------------- immutability -------------------

def test_posted_journal_and_lines_are_immutable(test_engine):
    with Session(test_engine) as db:
        owner = _make_user(db, username="owner_immut", role="owner")
        a = _base_accounts(db, owner)
        tx = _draft(db, actor=owner, tx_type="opening_balance", amount="77.00", source_id=a["cash"].id, dest_id=a["equity"].id)
        _approve_and_post(db, owner=owner, tx=tx)
        je = db.execute(select(JournalEntry).where(JournalEntry.transaction_id == tx.id)).scalar_one()
        jl = db.execute(select(JournalLine).where(JournalLine.journal_entry_id == je.id)).scalars().first()
        assert jl is not None

        with pytest.raises(Exception):
            db.execute(text("UPDATE journal_entries SET description='tamper' WHERE id=:id"), {"id": str(je.id)})
            db.commit()
        db.rollback()

        with pytest.raises(Exception):
            db.execute(text("UPDATE journal_lines SET debit_amount=999 WHERE id=:id"), {"id": str(jl.id)})
            db.commit()
        db.rollback()

        with pytest.raises(Exception):
            db.execute(text("DELETE FROM journal_lines WHERE id=:id"), {"id": str(jl.id)})
            db.commit()
        db.rollback()
