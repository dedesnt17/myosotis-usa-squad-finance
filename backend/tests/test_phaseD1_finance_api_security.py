"""Phase D1 finance API security hardening tests.

Covers CSRF + Origin validation on finance mutation endpoints.
Read-only GET endpoints must remain functional without mutation CSRF headers.

SAFETY:
- Default execution is SKIPPED because this repo's pytest conftest is bound to the shared
  `myosotis_usa_squad_test` DB and performs destructive per-test TRUNCATE cleanup.
- After C2-B bootstrap, running pytest on that shared DB can delete Owner/test data.
- To execute these tests, use a SEPARATE disposable test database and an explicit
  safety-reviewed test harness. Do NOT run against myosotis_usa_squad_test.

Prepared for Phase D1; execution may be pending disposable DB harness approval.
"""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import hash_password
from app.core.security_settings import AUTH_SECURITY_SETTINGS
from app.main import app as main_app
from app.models.finance import ChartOfAccount, FinancialTransaction, JournalEntry
from app.models.identity import User
from app.services import finance_service

# Hard guard: prevent accidental execution on shared test DB via default pytest runs.
if os.environ.get("MYOSOTIS_ALLOW_DISPOSABLE_DB_TESTS") != "1":
    pytest.skip(
        "Skipped by default: shared test DB is unsafe (conftest truncates). "
        "Prepare/run only on a separately approved disposable DB.",
        allow_module_level=True,
    )

ALLOWED_ORIGIN = "http://localhost:3000"
BAD_ORIGIN = "https://evil.example.com"


def _make_user(db: Session, *, username: str, role: str, password: str = "Pass!12345") -> User:
    user = User(
        id=uuid4(),
        username=username,
        password_hash=hash_password(password),
        display_name=username,
        role=role,
        is_active=True,
    )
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


def _login(client: TestClient, username: str, password: str = "Pass!12345") -> dict[str, str]:
    token = _csrf(client)
    r = client.post(
        "/api/v1/auth/login",
        json={"username": username, "password": password},
        headers={AUTH_SECURITY_SETTINGS.csrf_header_name: token, "Origin": ALLOWED_ORIGIN},
    )
    assert r.status_code == 200
    return {
        AUTH_SECURITY_SETTINGS.csrf_header_name: client.cookies.get(AUTH_SECURITY_SETTINGS.csrf_cookie_name),
        "Origin": ALLOWED_ORIGIN,
    }


def _mk_coa(db: Session, *, actor: User, code: str, name: str, account_type: str, account_subtype: str | None = None) -> ChartOfAccount:
    return finance_service.create_chart_of_account(
        db,
        actor=actor,
        payload={
            "code": code,
            "name": name,
            "account_type": account_type,
            "account_subtype": account_subtype,
            "is_postable": True,
            "is_active": True,
        },
        correlation_id=uuid4(),
    )


def _base_accounts(db: Session, owner: User):
    cash = _mk_coa(db, actor=owner, code=f"1000-{uuid4().hex[:6]}", name="Cash", account_type="asset", account_subtype="cash")
    bank = _mk_coa(db, actor=owner, code=f"1100-{uuid4().hex[:6]}", name="Bank", account_type="asset", account_subtype="bank")
    income = _mk_coa(db, actor=owner, code=f"4000-{uuid4().hex[:6]}", name="Revenue", account_type="income", account_subtype="other_income")
    expense = _mk_coa(db, actor=owner, code=f"5000-{uuid4().hex[:6]}", name="Expense", account_type="expense", account_subtype="operations")
    return {"cash": cash, "bank": bank, "income": income, "expense": expense}


def _draft_payload(cash_id: str, income_id: str, *, amount: str = "10.00") -> dict:
    return {
        "transaction_date": "2026-01-10",
        "transaction_type": "income",
        "amount": amount,
        "currency": "IDR",
        "description": "security test",
        "source_account_id": cash_id,
        "destination_account_id": income_id,
    }


def _create_draft_direct(db: Session, *, owner: User, cash_id, income_id, amount: str = "10.00") -> FinancialTransaction:
    return finance_service.create_transaction_draft(
        db,
        actor=owner,
        payload={
            "transaction_date": date(2026, 1, 10),
            "transaction_type": "income",
            "amount": Decimal(amount),
            "currency": "IDR",
            "description": "seed",
            "source_account_id": cash_id,
            "destination_account_id": income_id,
        },
        correlation_id=uuid4(),
    )


def _assert_mutation_rejected_no_side_effect(resp, *, expected_status: int = 403):
    assert resp.status_code == expected_status


def test_finance_get_endpoints_work_without_mutation_csrf_header(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_fin_get", role="owner")
            a = _base_accounts(db, owner)
            tx = _create_draft_direct(db, owner=owner, cash_id=a["cash"].id, income_id=a["income"].id)
            tx_id = str(tx.id)
            account_id = str(a["cash"].id)

        headers = _login(client, "owner_fin_get")
        # No CSRF header on GETs (Origin not required by GET handlers) - should still work.
        r = client.get("/api/v1/finance/accounts")
        assert r.status_code == 200
        r = client.get(f"/api/v1/finance/accounts/{account_id}")
        assert r.status_code == 200
        r = client.get("/api/v1/finance/transactions")
        assert r.status_code == 200
        r = client.get(f"/api/v1/finance/transactions/{tx_id}")
        assert r.status_code == 200
        r = client.get("/api/v1/finance/balances/accounts")
        assert r.status_code == 200
        r = client.get("/api/v1/finance/balances/cashflow-summary")
        assert r.status_code == 200
        r = client.get("/api/v1/finance/journals")
        assert r.status_code == 200
        # sanity: authenticated session exists
        assert headers[AUTH_SECURITY_SETTINGS.csrf_header_name]
    finally:
        main_app.dependency_overrides.clear()


def test_finance_mutations_reject_missing_csrf_origin_and_mismatch(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_fin_csrf", role="owner")
            a = _base_accounts(db, owner)
            cash_id, income_id = str(a["cash"].id), str(a["income"].id)

        auth_headers = _login(client, "owner_fin_csrf")
        csrf = auth_headers[AUTH_SECURITY_SETTINGS.csrf_header_name]

        payload = _draft_payload(cash_id, income_id)

        # Missing CSRF token header/cookie context -> rejected
        r = client.post("/api/v1/finance/transactions/drafts", json=payload, headers={"Origin": ALLOWED_ORIGIN})
        _assert_mutation_rejected_no_side_effect(r, expected_status=403)

        # Invalid origin -> rejected
        r = client.post(
            "/api/v1/finance/transactions/drafts",
            json=payload,
            headers={AUTH_SECURITY_SETTINGS.csrf_header_name: csrf, "Origin": BAD_ORIGIN},
        )
        _assert_mutation_rejected_no_side_effect(r, expected_status=403)

        # Mismatched CSRF token -> rejected
        r = client.post(
            "/api/v1/finance/transactions/drafts",
            json=payload,
            headers={AUTH_SECURITY_SETTINGS.csrf_header_name: "not-the-cookie-token", "Origin": ALLOWED_ORIGIN},
        )
        _assert_mutation_rejected_no_side_effect(r, expected_status=403)

        # No side effects: no transaction created
        with Session(test_engine) as db:
            count = db.execute(select(func.count()).select_from(FinancialTransaction)).scalar_one()
            assert int(count) == 0
    finally:
        main_app.dependency_overrides.clear()


def test_finance_mutation_succeeds_with_valid_csrf_and_origin(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_fin_ok", role="owner")
            a = _base_accounts(db, owner)
            cash_id, income_id = str(a["cash"].id), str(a["income"].id)

        headers = _login(client, "owner_fin_ok")
        r = client.post("/api/v1/finance/transactions/drafts", json=_draft_payload(cash_id, income_id), headers=headers)
        assert r.status_code == 201
        body = r.json()
        assert body["status"] == "draft"
    finally:
        main_app.dependency_overrides.clear()


def test_finance_patch_and_action_mutations_require_csrf_origin_and_non_owner_denied(test_engine):
    # Use separate clients to avoid cookie-jar/session overwrite when logging in different users.
    owner_client = _client(test_engine)
    mgmt_client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_fin_patch", role="owner")
            _make_user(db, username="mgmt_fin_patch", role="management")
            a = _base_accounts(db, owner)
            tx = _create_draft_direct(db, owner=owner, cash_id=a["cash"].id, income_id=a["income"].id)
            tx_id = str(tx.id)
            account_id = str(a["cash"].id)

        owner_headers = _login(owner_client, "owner_fin_patch")

        # PATCH without CSRF rejected
        r = owner_client.patch(f"/api/v1/finance/transactions/{tx_id}", json={"description": "x"}, headers={"Origin": ALLOWED_ORIGIN})
        assert r.status_code == 403

        # POST action without Origin rejected
        r = owner_client.post(
            f"/api/v1/finance/transactions/{tx_id}/submit",
            json={"note": "x"},
            headers={AUTH_SECURITY_SETTINGS.csrf_header_name: owner_headers[AUTH_SECURITY_SETTINGS.csrf_header_name]},
        )
        assert r.status_code == 403

        # PATCH with valid CSRF+Origin succeeds
        r = owner_client.patch(f"/api/v1/finance/transactions/{tx_id}", json={"description": "updated"}, headers=owner_headers)
        assert r.status_code == 200
        assert r.json()["description"] == "updated"

        # Non-owner denied (even with valid CSRF) and no mutation
        mgmt_headers = _login(mgmt_client, "mgmt_fin_patch")
        r = mgmt_client.post(f"/api/v1/finance/transactions/{tx_id}/submit", json={"note": "no"}, headers=mgmt_headers)
        assert r.status_code == 403
        with Session(test_engine) as db:
            tx_db = db.execute(select(FinancialTransaction).where(FinancialTransaction.id == tx.id)).scalar_one()
            assert tx_db.status == "draft"

        # Owner can submit with valid CSRF+Origin
        r = owner_client.post(f"/api/v1/finance/transactions/{tx_id}/submit", json={"note": "ok"}, headers=owner_headers)
        assert r.status_code == 200
        assert r.json()["status"] == "pending_approval"

        # Account PATCH also protected
        r = owner_client.patch(f"/api/v1/finance/accounts/{account_id}", json={"description": "nope"}, headers={"Origin": ALLOWED_ORIGIN})
        assert r.status_code == 403
    finally:
        main_app.dependency_overrides.clear()


def test_finance_reject_cancel_post_reverse_require_csrf_origin(test_engine):
    client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_fin_actions", role="owner")
            a = _base_accounts(db, owner)
            tx = _create_draft_direct(db, owner=owner, cash_id=a["cash"].id, income_id=a["income"].id)
            tx_id = str(tx.id)
            cash_id = a["cash"].id
            income_id = a["income"].id

        owner_headers = _login(client, "owner_fin_actions")
        # move to pending_approval
        r = client.post(f"/api/v1/finance/transactions/{tx_id}/submit", json={"note": "s"}, headers=owner_headers)
        assert r.status_code == 200

        # reject without CSRF
        r = client.post(f"/api/v1/finance/transactions/{tx_id}/reject", json={"note": "bad"}, headers={"Origin": ALLOWED_ORIGIN})
        assert r.status_code == 403
        with Session(test_engine) as db:
            tx_db = db.execute(select(FinancialTransaction).where(FinancialTransaction.id == tx.id)).scalar_one()
            assert tx_db.status == "pending_approval"

        # valid reject
        r = client.post(f"/api/v1/finance/transactions/{tx_id}/reject", json={"note": "bad"}, headers=owner_headers)
        assert r.status_code == 200
        assert r.json()["status"] == "rejected"

        # create another tx for cancel path
        with Session(test_engine) as db:
            owner_db = db.execute(select(User).where(User.username == "owner_fin_actions")).scalar_one()
            tx2 = _create_draft_direct(db, owner=owner_db, cash_id=cash_id, income_id=income_id, amount="11.00")
            tx2_id = str(tx2.id)
        # cancel missing origin
        r = client.post(
            f"/api/v1/finance/transactions/{tx2_id}/cancel",
            json={"note": "cancel"},
            headers={AUTH_SECURITY_SETTINGS.csrf_header_name: owner_headers[AUTH_SECURITY_SETTINGS.csrf_header_name]},
        )
        assert r.status_code == 403
        # cancel valid
        r = client.post(f"/api/v1/finance/transactions/{tx2_id}/cancel", json={"note": "cancel"}, headers=owner_headers)
        assert r.status_code == 200
        assert r.json()["status"] == "cancelled"

        # post path (needs approved tx) and reverse protected too
        with Session(test_engine) as db:
            owner_db = db.execute(select(User).where(User.username == "owner_fin_actions")).scalar_one()
            tx3 = _create_draft_direct(db, owner=owner_db, cash_id=cash_id, income_id=income_id, amount="12.00")
            tx3_id = str(tx3.id)
        r = client.post(f"/api/v1/finance/transactions/{tx3_id}/submit", json={}, headers=owner_headers)
        assert r.status_code == 200
        r = client.post(f"/api/v1/finance/transactions/{tx3_id}/approve", json={}, headers=owner_headers)
        assert r.status_code == 200
        # post missing CSRF
        r = client.post(f"/api/v1/finance/transactions/{tx3_id}/post", json={}, headers={"Origin": ALLOWED_ORIGIN})
        assert r.status_code == 403
        r = client.post(f"/api/v1/finance/transactions/{tx3_id}/post", json={}, headers=owner_headers)
        assert r.status_code == 200
        assert r.json()["status"] == "posted"
        # reverse missing CSRF
        r = client.post(f"/api/v1/finance/transactions/{tx3_id}/reverse", json={"note": "rev"}, headers={"Origin": ALLOWED_ORIGIN})
        assert r.status_code == 403
        r = client.post(f"/api/v1/finance/transactions/{tx3_id}/reverse", json={"note": "rev"}, headers=owner_headers)
        assert r.status_code == 200
        assert r.json()["status"] == "posted"
        # confirm no extra side effects from rejected calls: only 1 journal for tx3
        with Session(test_engine) as db:
            jes = list(db.execute(select(JournalEntry).where(JournalEntry.transaction_id == tx3.id)).scalars().all())
            assert len(jes) == 1
    finally:
        main_app.dependency_overrides.clear()

def test_management_finance_read_only_allowed_and_mutations_denied(test_engine):
    owner_client = _client(test_engine)
    mgmt_client = _client(test_engine)
    try:
        with Session(test_engine) as db:
            owner = _make_user(db, username="owner_fin_ro", role="owner")
            _make_user(db, username="mgmt_fin_ro", role="management")
            a = _base_accounts(db, owner)
            tx = _create_draft_direct(db, owner=owner, cash_id=a["cash"].id, income_id=a["income"].id)
            tx_id = str(tx.id)
            cash_id = str(a["cash"].id)
            income_id = str(a["income"].id)

        owner_headers = _login(owner_client, "owner_fin_ro")
        mgmt_headers = _login(mgmt_client, "mgmt_fin_ro")

        # Management can read approved finance endpoints.
        read_paths = [
            "/api/v1/finance/accounts",
            "/api/v1/finance/transactions",
            f"/api/v1/finance/transactions/{tx_id}",
            f"/api/v1/finance/transactions/{tx_id}/approvals",
            "/api/v1/finance/journals",
            "/api/v1/finance/balances/accounts",
            "/api/v1/finance/balances/cashflow-summary",
        ]
        for path in read_paths:
            r = mgmt_client.get(path, headers=mgmt_headers)
            assert r.status_code == 200, (path, r.text)

        # Pending approvals remains forbidden for management.
        r = mgmt_client.get("/api/v1/finance/transactions/pending-approvals", headers=mgmt_headers)
        assert r.status_code == 403

        # Owner still can read pending approvals endpoint (authorized path).
        r = owner_client.get("/api/v1/finance/transactions/pending-approvals", headers=owner_headers)
        assert r.status_code == 200

        # Management cannot mutate/create/approve/post/reverse.
        mutation_cases = [
            ("post", "/api/v1/finance/accounts", {"code": f"1999-{uuid4().hex[:4]}", "name": "Nope", "account_type": "asset", "account_subtype": "cash", "normal_balance": "debit", "is_postable": True}),
            ("post", "/api/v1/finance/transactions/drafts", _draft_payload(cash_id, income_id)),
            ("patch", f"/api/v1/finance/transactions/{tx_id}", {"description": "mgmt edit"}),
            ("post", f"/api/v1/finance/transactions/{tx_id}/submit", {"note": "x"}),
            ("post", f"/api/v1/finance/transactions/{tx_id}/approve", {"note": "x"}),
            ("post", f"/api/v1/finance/transactions/{tx_id}/reject", {"note": "x"}),
            ("post", f"/api/v1/finance/transactions/{tx_id}/cancel", {"note": "x"}),
            ("post", f"/api/v1/finance/transactions/{tx_id}/post", {"note": "x"}),
            ("post", f"/api/v1/finance/transactions/{tx_id}/reverse", {"note": "x"}),
        ]
        for method, path, payload in mutation_cases:
            if method == "post":
                r = mgmt_client.post(path, json=payload, headers=mgmt_headers)
            else:
                r = mgmt_client.patch(path, json=payload, headers=mgmt_headers)
            assert r.status_code == 403, (method, path, r.text)

        # No mutation side effects: draft still exists unchanged.
        with Session(test_engine) as db:
            tx_db = db.execute(select(FinancialTransaction).where(FinancialTransaction.id == tx.id)).scalar_one()
            assert tx_db.status == "draft"
            assert tx_db.description == "seed"
    finally:
        main_app.dependency_overrides.clear()
