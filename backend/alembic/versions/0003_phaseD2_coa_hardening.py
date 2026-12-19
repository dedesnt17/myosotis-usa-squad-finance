"""Phase D.2: COA classification hardening (account_subtype/cashflow_category + guards).

Revision ID: 0003_phaseD2_coa_hardening
Revises: 0002_phaseD_finance_core
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_phaseD2_coa_hardening"
down_revision: str | Sequence[str] | None = "0002_phaseD_finance_core"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALLOWED_SUBTYPES = (
    "cash",
    "bank",
    "accounts_receivable",
    "other_asset",
    "accounts_payable",
    "other_liability",
    "opening_balance_equity",
    "retained_earnings",
    "sponsorship_income",
    "tournament_prize_income",
    "other_income",
    "player_salary",
    "coach_analyst_salary",
    "tournament_expenses",
    "jersey_equipment",
    "operations",
    "other_expense",
)


def upgrade() -> None:
    op.add_column("chart_of_accounts", sa.Column("account_subtype", sa.String(length=40), nullable=True))
    op.add_column("chart_of_accounts", sa.Column("cashflow_category", sa.String(length=20), nullable=True))

    subtype_list = ", ".join(f"'{v}'" for v in ALLOWED_SUBTYPES)
    op.create_check_constraint(
        "ck_chart_of_accounts_account_subtype_valid",
        "chart_of_accounts",
        f"account_subtype IS NULL OR account_subtype IN ({subtype_list})",
    )
    op.create_check_constraint(
        "ck_chart_of_accounts_cashflow_category_valid",
        "chart_of_accounts",
        "cashflow_category IS NULL OR cashflow_category IN ('operating','investing','financing','non_cash')",
    )
    # If subtype indicates cash/bank, account must be asset.
    op.create_check_constraint(
        "ck_chart_of_accounts_cash_bank_subtype_is_asset",
        "chart_of_accounts",
        "(account_subtype NOT IN ('cash','bank') OR account_type = 'asset')",
    )
    # Parent posting guard is handled in service; DB keeps referential integrity.

    op.create_index("ix_chart_of_accounts_subtype", "chart_of_accounts", ["account_subtype"], unique=False)
    # Prevent double reversal race: only one reversal journal per original journal.
    op.execute("""
        CREATE UNIQUE INDEX uq_journal_entries_reversal_of_original
        ON journal_entries (reversal_of_journal_entry_id)
        WHERE reversal_of_journal_entry_id IS NOT NULL
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_journal_entries_reversal_of_original")
    op.drop_index("ix_chart_of_accounts_subtype", table_name="chart_of_accounts")
    op.drop_constraint("ck_chart_of_accounts_cash_bank_subtype_is_asset", "chart_of_accounts", type_="check")
    op.drop_constraint("ck_chart_of_accounts_cashflow_category_valid", "chart_of_accounts", type_="check")
    op.drop_constraint("ck_chart_of_accounts_account_subtype_valid", "chart_of_accounts", type_="check")
    op.drop_column("chart_of_accounts", "cashflow_category")
    op.drop_column("chart_of_accounts", "account_subtype")
