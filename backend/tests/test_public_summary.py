"""Link ringkasan tanpa login: tertutup tanpa token yang benar."""

from decimal import Decimal

import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from app.api.v1 import public

pytestmark = pytest.mark.no_db

TOKEN = "x" * 43


def use_token(monkeypatch, value):
    settings = type("S", (), {"executive_share_token": SecretStr(value)})()
    monkeypatch.setattr(public, "get_settings", lambda: settings)


@pytest.mark.parametrize("configured,sent", [("", ""), ("pendek", "pendek"), (TOKEN, ""), (TOKEN, "y" * 43)])
def test_token_ditolak(monkeypatch, configured, sent):
    use_token(monkeypatch, configured)
    with pytest.raises(HTTPException) as err:
        public.require_share_token(sent)
    assert err.value.status_code == 404


def test_token_benar(monkeypatch):
    use_token(monkeypatch, TOKEN)
    assert public.require_share_token(TOKEN) is None


def test_monthly_series():
    rows = [("2026-11", "expense", Decimal("10")), ("2026-09", "income", Decimal("-40"))]
    assert public.monthly_series(rows) == [
        {"month": "2026-09", "income": "40", "expense": "0"},
        {"month": "2026-11", "income": "0", "expense": "10"},
    ]
