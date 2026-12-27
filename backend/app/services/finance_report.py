"""Laporan keuangan PDF. Semua angka dihitung dari jurnal posted; tidak memakai AI."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.permissions import Permission
from app.models.finance import ChartOfAccount, JournalEntry, JournalLine
from app.models.identity import User
from app.services import finance_service

ZERO = Decimal("0.00")


def today_jakarta() -> date:
    return datetime.now(ZoneInfo("Asia/Jakarta")).date()


def build_report(db: Session, *, actor: User, start: date | None, end: date) -> dict[str, Any]:
    finance_service._require_user_perm(actor, Permission.FINANCE_RAW_READ)
    posted = [JournalEntry.status == "posted", JournalEntry.entry_date <= end]
    in_period = posted + ([JournalEntry.entry_date >= start] if start else [])

    def totals(filters):
        return db.execute(
            select(
                ChartOfAccount.account_type, ChartOfAccount.account_subtype,
                func.sum(JournalLine.debit_amount - JournalLine.credit_amount),
            )
            .join(JournalLine, JournalLine.account_id == ChartOfAccount.id)
            .join(JournalEntry, JournalEntry.id == JournalLine.journal_entry_id)
            .where(*filters)
            .group_by(ChartOfAccount.account_type, ChartOfAccount.account_subtype)
        ).all()

    period = totals(in_period)
    income = -sum((v for t, _s, v in period if t == "income"), ZERO)
    expense = sum((v for t, _s, v in period if t == "expense"), ZERO)
    closing = totals(posted)

    def balance(account_type, subtype, sign=1):
        return sign * sum((v for t, s, v in closing if t == account_type and s == subtype), ZERO)

    entries = db.execute(
        select(JournalEntry.entry_date, JournalEntry.entry_no, JournalEntry.description,
               func.sum(JournalLine.debit_amount))
        .join(JournalLine, JournalLine.journal_entry_id == JournalEntry.id)
        .where(*in_period)
        .group_by(JournalEntry.id)
        .order_by(JournalEntry.entry_date, JournalEntry.entry_no)
    ).all()

    return {
        "start": start, "end": end, "income": income, "expense": expense, "net": income - expense,
        "balances": [
            ("Kas tunai", balance("asset", "cash")),
            ("Bank", balance("asset", "bank")),
            ("Piutang", balance("asset", "accounts_receivable")),
            ("Utang usaha", balance("liability", "accounts_payable", -1)),
        ],
        "entries": [tuple(e) for e in entries],
    }


def rupiah(value: Decimal) -> str:
    text = f"{abs(value):,.2f}".replace(",", "~").replace(".", ",").replace("~", ".")
    return f"{'-' if value < 0 else ''}Rp {text}"


def render_pdf(report: dict[str, Any]) -> bytes:
    styles = getSampleStyleSheet()
    cell = styles["BodyText"]
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, title="Laporan Keuangan", leftMargin=16 * mm, rightMargin=16 * mm)

    def table(rows, widths, header=False):
        style = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#d9dbe0")),
                 ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (-1, 0), (-1, -1), "RIGHT")]
        if header:
            style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eff0f3")),
                      ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
        t = Table(rows, colWidths=widths, repeatRows=1 if header else 0)
        t.setStyle(TableStyle(style))
        return t

    start, end = report["start"], report["end"]
    period = f"{start:%d/%m/%Y} s.d. {end:%d/%m/%Y}" if start else f"Seluruh data s.d. {end:%d/%m/%Y}"
    story = [
        Paragraph("Laporan Keuangan - Myosotis x USA Squad", styles["Title"]),
        Paragraph(f"Periode: {period}. Hanya transaksi yang sudah diposting.", cell),
        Spacer(1, 10),
        Paragraph("Pemasukan dan pengeluaran periode ini", styles["Heading2"]),
        table([["Total pemasukan", rupiah(report["income"])], ["Total pengeluaran", rupiah(report["expense"])],
               ["Selisih", rupiah(report["net"])]], [110 * mm, 60 * mm]),
        Paragraph(f"Saldo per {end:%d/%m/%Y}", styles["Heading2"]),
        table([[label, rupiah(value)] for label, value in report["balances"]], [110 * mm, 60 * mm]),
        Paragraph("Rincian jurnal periode ini", styles["Heading2"]),
    ]
    if report["entries"]:
        rows = [["Tanggal", "Nomor", "Keterangan", "Nominal"]]
        rows += [[f"{d:%d/%m/%Y}", Paragraph(escape(no), cell), Paragraph(escape(desc), cell), rupiah(amount)]
                 for d, no, desc, amount in report["entries"]]
        story.append(table(rows, [22 * mm, 47 * mm, 70 * mm, 36 * mm], header=True))
    else:
        story.append(Paragraph("Tidak ada transaksi posted pada periode ini.", cell))
    doc.build(story)
    return out.getvalue()
