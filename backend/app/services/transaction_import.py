"""Impor transaksi dari Excel (.xlsx) menjadi DRAFT.

Tidak pernah submit/approve/post. Aturan akun dan penyimpanan memakai finance_service.
"""

from __future__ import annotations

import hashlib
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import Any
from uuid import UUID

from openpyxl import load_workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import FinancialTransaction
from app.models.identity import User
from app.services import finance_service

SHEET_NAME = "Transaksi"
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_UNZIPPED_BYTES = 20 * 1024 * 1024
MAX_ROWS = 500
MAX_AMOUNT = Decimal("999999999999.99")
HEADERS = ["Tanggal", "Jenis", "Nominal (IDR)", "Deskripsi", "Kode Akun Kas/Bank",
           "Kode Akun Lawan", "Kategori", "Pihak Terkait", "Catatan"]
TYPES = {"pemasukan": "income", "pengeluaran": "expense", "transfer": "transfer", "saldo awal": "opening_balance"}


class ImportFileError(ValueError):
    """File tidak bisa dibaca sama sekali."""


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def read_rows(data: bytes) -> list[tuple[int, list[Any]]]:
    if len(data) > MAX_FILE_BYTES:
        raise ImportFileError("Ukuran file maksimal 2 MB.")
    try:
        with zipfile.ZipFile(BytesIO(data)) as archive:
            if sum(i.file_size for i in archive.infolist()) > MAX_UNZIPPED_BYTES:
                raise ImportFileError("Isi file terlalu besar.")
        book = load_workbook(BytesIO(data), read_only=True, data_only=True)
    except ImportFileError:
        raise
    except Exception as exc:
        raise ImportFileError("File tidak bisa dibaca. Pastikan formatnya .xlsx.") from exc
    if SHEET_NAME not in book.sheetnames:
        raise ImportFileError(f'Sheet "{SHEET_NAME}" tidak ditemukan. Gunakan template.')

    iterator = book[SHEET_NAME].iter_rows(max_col=len(HEADERS), values_only=True)
    header = [_text(v).rstrip(" *") for v in next(iterator, ())]
    if header != HEADERS:
        raise ImportFileError("Judul kolom tidak sesuai template.")

    rows: list[tuple[int, list[Any]]] = []
    for number, values in enumerate(iterator, start=2):
        cells = list(values) + [None] * (len(HEADERS) - len(values))
        if not any(_text(v) for v in cells):
            continue
        if len(rows) >= MAX_ROWS:
            raise ImportFileError(f"Maksimal {MAX_ROWS} transaksi per file.")
        rows.append((number, cells))
    if not rows:
        raise ImportFileError("Tidak ada baris transaksi di file.")
    return rows


def _parse_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(_text(value), "%d/%m/%Y").date()
    except ValueError:
        return None


def _parse_amount(value: Any) -> Decimal | None:
    if isinstance(value, bool):
        return None
    try:
        amount = Decimal(_text(value) if isinstance(value, str) else str(value))
    except InvalidOperation:
        return None
    if not amount.is_finite() or amount <= 0 or amount > MAX_AMOUNT:
        return None
    if amount != amount.quantize(Decimal("0.01")):
        return None
    return amount.quantize(Decimal("0.01"))


def parse_row(number: int, cells: list[Any], accounts: dict[str, Any]) -> dict[str, Any]:
    raw_date, raw_type, raw_amount, raw_desc, raw_cash, raw_other, raw_cat, raw_party, raw_note = cells
    errors: list[str] = []

    tx_date = _parse_date(raw_date)
    if tx_date is None:
        errors.append("Tanggal harus diisi (DD/MM/YYYY).")
    tx_type = TYPES.get(_text(raw_type).lower())
    if tx_type is None:
        errors.append("Jenis harus Pemasukan, Pengeluaran, Transfer, atau Saldo Awal.")
    amount = _parse_amount(raw_amount)
    if amount is None:
        errors.append("Nominal harus angka lebih dari 0, maksimal 2 desimal.")
    description = _text(raw_desc)
    if not description:
        errors.append("Deskripsi wajib diisi.")
    category, party = _text(raw_cat), _text(raw_party)
    if len(category) > 64:
        errors.append("Kategori maksimal 64 karakter.")
    if len(party) > 160:
        errors.append("Pihak Terkait maksimal 160 karakter.")

    cash_code, other_code = _text(raw_cash), _text(raw_other)
    cash, other = accounts.get(cash_code), accounts.get(other_code)
    for code, account, label in ((cash_code, cash, "Kas/Bank"), (other_code, other, "Lawan")):
        if account is None:
            errors.append(f"Kode akun {label} '{code}' tidak ditemukan." if code else f"Kode akun {label} wajib diisi.")

    payload = None
    if tx_type and cash is not None and other is not None:
        # Pengeluaran: sumbernya akun beban, tujuannya kas/bank (konvensi finance_service).
        source, dest = (other, cash) if tx_type == "expense" else (cash, other)
        try:
            finance_service._validate_accounts_for_type(tx_type=tx_type, source=source, dest=dest)
        except finance_service.FinanceError as exc:
            errors.append(f"Akun tidak cocok untuk jenis ini: {exc.detail}")
        if not errors:
            payload = {
                "transaction_date": tx_date, "transaction_type": tx_type, "amount": amount,
                "description": description, "category": category or None, "counterparty": party or None,
                "notes": _text(raw_note) or None, "source_account_id": source.id, "destination_account_id": dest.id,
            }

    return {
        "row": number,
        "transaction_date": tx_date.isoformat() if tx_date else _text(raw_date),
        "type": _text(raw_type),
        "amount": str(amount) if amount is not None else _text(raw_amount),
        "description": description,
        "errors": errors,
        "payload": payload,
    }


def run_import(db: Session, *, actor: User, data: bytes, commit: bool, correlation_id: UUID) -> dict[str, Any]:
    raw_rows = read_rows(data)
    accounts = {a.code: a for a in finance_service.list_chart_of_accounts(db, actor=actor)}
    rows = [parse_row(number, cells, accounts) for number, cells in raw_rows]

    # Upload ulang file yang sama tidak boleh menggandakan transaksi.
    digest = hashlib.sha256(data).hexdigest()[:24]
    keys = {r["row"]: f"xlsx:{digest}:{r['row']}" for r in rows}
    done = set(db.execute(select(FinancialTransaction.idempotency_key).where(
        FinancialTransaction.idempotency_key.in_(list(keys.values())))).scalars())
    for row in rows:
        row["already_imported"] = keys[row["row"]] in done
        row["possible_duplicate"] = False
        p = row["payload"]
        if p and not row["already_imported"]:
            row["possible_duplicate"] = db.execute(select(FinancialTransaction.id).where(
                FinancialTransaction.transaction_date == p["transaction_date"],
                FinancialTransaction.amount == p["amount"],
                FinancialTransaction.description == p["description"],
            ).limit(1)).first() is not None

    invalid = sum(1 for r in rows if r["errors"])
    created = 0
    if commit and not invalid:
        for row in rows:
            if row["already_imported"]:
                continue
            finance_service.create_transaction_draft(
                db, actor=actor, correlation_id=correlation_id,
                payload={**row["payload"], "idempotency_key": keys[row["row"]]},
            )
            created += 1

    for row in rows:
        del row["payload"]
    return {"status": "ok", "committed": commit and not invalid, "created": created,
            "total": len(rows), "invalid": invalid, "rows": rows}
