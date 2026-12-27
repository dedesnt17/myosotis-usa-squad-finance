"""Laporan PDF (Owner: finance.raw.read)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.api.authz import require_permission
from app.core.config import get_settings
from app.core.database import get_db
from app.core.permissions import Permission
from app.models.identity import User
from app.services import finance_report

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])


@router.get("/finance.pdf")
def finance_pdf(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    db: Session = Depends(get_db),
    actor: User = Depends(require_permission(Permission.FINANCE_RAW_READ)),
):
    end = end or finance_report.today_jakarta()
    if start and start > end:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tanggal awal melebihi tanggal akhir.")
    pdf = finance_report.render_pdf(finance_report.build_report(db, actor=actor, start=start, end=end))
    name = f"laporan-keuangan-{start or 'awal'}-{end}.pdf"
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/share-link")
def share_link(response: Response, _actor: User = Depends(require_permission(Permission.FINANCE_RAW_READ))):
    response.headers["Cache-Control"] = "no-store"
    return {"token": get_settings().executive_share_token.get_secret_value().strip() or None}
