from datetime import datetime
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from openpyxl import Workbook

from app.services import transaction_import as ti

pytestmark = pytest.mark.no_db


def _account(code, account_type, subtype=None):
    return SimpleNamespace(id=uuid4(), code=code, account_type=account_type, account_subtype=subtype,
                           is_active=True, is_postable=True)


ACCOUNTS = {a.code: a for a in (_account("1", "asset", "bank"), _account("5", "expense", "operations"))}


def _book(rows, header=None):
    book = Workbook()
    sheet = book.active
    sheet.title = ti.SHEET_NAME
    sheet.append(header or ti.HEADERS)
    for row in rows:
        sheet.append(row)
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def _parse(row):
    number, cells = ti.read_rows(_book([row]))[0]
    return ti.parse_row(number, cells, ACCOUNTS)


def test_expense_maps_expense_account_as_source():
    result = _parse([datetime(2026, 12, 1), "Pengeluaran", 1500000, "Sewa", "1", "5"])
    assert result["errors"] == []
    assert result["payload"]["source_account_id"] == ACCOUNTS["5"].id
    assert result["payload"]["destination_account_id"] == ACCOUNTS["1"].id
    assert result["payload"]["amount"] == Decimal("1500000.00")


@pytest.mark.parametrize("row", [
    [datetime(2026, 12, 1), "Pengeluaran", -5, "x", "1", "5"],
    [datetime(2026, 12, 1), "Pengeluaran", "Rp 5.000", "x", "1", "5"],
    [datetime(2026, 12, 1), "Pengeluaran", 1.005, "x", "1", "5"],
    [datetime(2026, 12, 1), "Pemasukan", 5, "x", "1", "5"],
    [datetime(2026, 12, 1), "Pengeluaran", 5, "x", "1", "999"],
    ["kemarin", "Pengeluaran", 5, "x", "1", "5"],
])
def test_bad_rows_are_rejected(row):
    result = _parse(row)
    assert result["errors"]
    assert result["payload"] is None


@pytest.mark.parametrize("data", [b"bukan excel", _book([]), _book([[1]], header=["Salah"])])
def test_unreadable_files_are_rejected(data):
    with pytest.raises(ti.ImportFileError):
        ti.read_rows(data)
