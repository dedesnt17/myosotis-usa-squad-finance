"""Phase F2: allow multiple active management users; enforce single active owner (DB guard).

Revision ID: 0005_f2_user_mgmt_schema
Revises: 0004_phaseF_ai_db_foundation
Create Date: 2026-12-18
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# NOTE: revision id shortened to fit alembic_version.version_num varchar(32).
revision: str = "0005_f2_user_mgmt_schema"
down_revision: str | Sequence[str] | None = "0004_phaseF_ai_db_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Allow multiple active management users (F2 decision): remove single-active-management guard.
    op.drop_index("uq_users_active_management", table_name="users")

    # DB guard: at most one active owner. "At least one active owner" is enforced by
    # application/bootstrap procedure (cannot be expressed as a simple partial unique index).
    op.create_index(
        "uq_users_one_active_owner",
        "users",
        ["role"],
        unique=True,
        postgresql_where=sa.text("role = 'owner' AND is_active = TRUE"),
    )


def downgrade() -> None:
    # Reverse owner-active guard.
    op.drop_index("uq_users_one_active_owner", table_name="users")

    # Restore legacy single-active-management guard.
    # NOTE: This will fail if more than one active management user exists.
    op.create_index(
        "uq_users_active_management",
        "users",
        ["role"],
        unique=True,
        postgresql_where=sa.text("role = 'management' AND is_active = TRUE"),
    )
