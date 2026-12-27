from datetime import date
from decimal import Decimal

import pytest

from app.services import finance_report as report

pytestmark = pytest.mark.no_db


def test_rupiah_format():
    assert report.rupiah(Decimal("1234567.5")) == "Rp 1.234.567,50"
    assert report.rupiah(Decimal("-10")) == "-Rp 10,00"


def test_render_pdf_escapes_markup():
    data = {"start": None, "end": date(2026, 12, 26), "income": Decimal("1"), "expense": Decimal("0"), "net": Decimal("1"),
            "balances": [("Bank", Decimal("1"))], "entries": [(date(2026, 12, 1), "JE-1", "<b>rusak & <i>", Decimal("1"))]}
    assert report.render_pdf(data).startswith(b"%PDF")
