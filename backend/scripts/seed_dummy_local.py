"""Isi data DUMMY untuk melihat tampilan UI. Khusus database test lokal.

Semua angka di sini karangan. Data dibuat lewat finance_service (aturan jurnal,
approval, dan audit yang sama dengan aplikasi). Jurnal posted tidak bisa dihapus:
untuk membersihkannya, drop lalu buat ulang database test.

Pakai:  python backend/scripts/seed_dummy_local.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, select

from app.core.config import get_settings

ALLOWED_DB_NAME = "myosotis_usa_squad_test"


def _guard() -> None:
    s = get_settings()
    url = s.build_database_url()
    if s.app_env != "local" or url.database != ALLOWED_DB_NAME or url.host not in {"localhost", "127.0.0.1", "::1"}:
        raise SystemExit(f"DITOLAK: data dummy hanya boleh masuk ke {ALLOWED_DB_NAME} di komputer lokal (APP_ENV=local).")


# kode, nama, tipe, subtipe
ACCOUNTS = [
    ("D-1001", "Kas Tunai", "asset", "cash"),
    ("D-1002", "Bank Operasional", "asset", "bank"),
    ("D-1101", "Piutang Sponsor", "asset", "accounts_receivable"),
    ("D-2001", "Utang Vendor", "liability", "accounts_payable"),
    ("D-3001", "Ekuitas Awal", "equity", "opening_balance_equity"),
    ("D-4001", "Sponsorship", "income", "sponsorship_income"),
    ("D-4002", "Hadiah Turnamen", "income", "tournament_prize_income"),
    ("D-5001", "Gaji Pemain", "expense", "player_salary"),
    ("D-5002", "Gaji Coach", "expense", "coach_analyst_salary"),
    ("D-5003", "Biaya Turnamen", "expense", "tournament_expenses"),
    ("D-5004", "Jersey & Peralatan", "expense", "jersey_equipment"),
    ("D-5005", "Operasional", "expense", "operations"),
]

# tanggal, jenis, nominal, deskripsi, akun source, akun destination, status akhir
TRANSACTIONS = [
    (date(2026, 9, 1), "opening_balance", 25_000_000, "Saldo awal bank", "D-1002", "D-3001", "posted"),
    (date(2026, 9, 1), "opening_balance", 3_000_000, "Saldo awal kas", "D-1001", "D-3001", "posted"),
    (date(2026, 9, 10), "income", 40_000_000, "Sponsorship tahap 1", "D-1002", "D-4001", "posted"),
    (date(2026, 10, 5), "income", 15_000_000, "Hadiah turnamen regional", "D-1002", "D-4002", "posted"),
    (date(2026, 10, 25), "expense", 18_000_000, "Gaji pemain Oktober", "D-5001", "D-1002", "posted"),
    (date(2026, 10, 25), "expense", 6_000_000, "Gaji coach Oktober", "D-5002", "D-1002", "posted"),
    (date(2026, 11, 3), "expense", 7_500_000, "Jersey musim baru", "D-5004", "D-1002", "posted"),
    (date(2026, 11, 12), "transfer", 4_000_000, "Isi kas tunai", "D-1002", "D-1001", "posted"),
    (date(2026, 11, 18), "expense", 2_500_000, "Operasional bootcamp", "D-5005", "D-1001", "posted"),
    (date(2026, 11, 28), "adjustment", 12_000_000, "Invoice sponsor belum dibayar", "D-1101", "D-4001", "posted"),
    (date(2026, 12, 4), "adjustment", 5_500_000, "Tagihan vendor turnamen", "D-5003", "D-2001", "posted"),
    (date(2026, 12, 10), "income", 8_000_000, "Sponsorship tambahan", "D-1002", "D-4001", "approved"),
    (date(2026, 12, 12), "expense", 1_750_000, "Sewa studio konten", "D-5005", "D-1002", "rejected"),
    (date(2026, 12, 14), "expense", 900_000, "Transport scrim", "D-5005", "D-1001", "cancelled"),
    (date(2026, 12, 15), "expense", 3_200_000, "Pendaftaran turnamen", "D-5003", "D-1002", "pending_approval"),
    (date(2026, 12, 18), "expense", 1_400_000, "Peripheral pemain", "D-5004", "D-1002", "pending_approval"),
    (date(2026, 12, 20), "expense", 650_000, "Konsumsi latihan", "D-5005", "D-1001", "draft"),
]


def main() -> int:
    _guard()

    from app.core.database import SessionLocal
    from app.models.finance import ChartOfAccount, FinancialTransaction
    from app.models.identity import User
    from app.services import finance_service as fs

    with SessionLocal() as db:
        owner = db.execute(select(User).where(User.role == "owner", User.is_active.is_(True))).scalar_one_or_none()
        if owner is None:
            raise SystemExit("Belum ada akun Owner. Jalankan bootstrap_owner.py dulu.")
        if db.execute(select(func.count()).select_from(FinancialTransaction)).scalar_one():
            raise SystemExit("Database sudah berisi transaksi. Tidak ada yang ditambahkan.")

        cid = uuid4()  # satu jejak audit untuk seluruh proses seed
        ids = {a.code: a.id for a in db.execute(select(ChartOfAccount)).scalars()}
        for code, name, account_type, subtype in ACCOUNTS:
            if code not in ids:
                row = fs.create_chart_of_account(db, actor=owner, correlation_id=cid, payload={
                    "code": code, "name": name, "account_type": account_type, "account_subtype": subtype,
                    "description": "Data dummy untuk pratinjau UI",
                })
                ids[code] = row.id

        for n, (tx_date, tx_type, amount, desc, src, dst, target) in enumerate(TRANSACTIONS, 1):
            note = "Data dummy"
            tx = fs.create_transaction_draft(db, actor=owner, correlation_id=cid, payload={
                "reference_no": f"DUMMY-{n:03d}", "transaction_date": tx_date, "transaction_type": tx_type,
                "amount": amount, "description": desc, "notes": note,
                "source_account_id": ids[src], "destination_account_id": ids[dst],
            })
            if target == "draft":
                continue
            if target == "cancelled":
                fs.cancel_transaction(db, actor=owner, correlation_id=cid, tx_id=tx.id, note=note)
                continue
            fs.submit_transaction_for_approval(db, actor=owner, correlation_id=cid, tx_id=tx.id)
            if target == "rejected":
                fs.reject_transaction(db, actor=owner, correlation_id=cid, tx_id=tx.id, note=note)
            elif target in {"approved", "posted"}:
                fs.approve_transaction(db, actor=owner, correlation_id=cid, tx_id=tx.id, note=note)
                if target == "posted":
                    fs.post_transaction(db, actor=owner, correlation_id=cid, tx_id=tx.id, note=note)

        print(f"OK: {len(ACCOUNTS)} akun dan {len(TRANSACTIONS)} transaksi dummy dibuat di {ALLOWED_DB_NAME}.")
        for key, value in fs.compute_cashflow_summary_aggregate(db).items():
            print(f"  {key} = {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
