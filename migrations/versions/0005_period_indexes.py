"""Индексы под выборку периода: объект+год+месяц и услуга+год+месяц.

Revision ID: 0005_period_indexes
Revises: 0004_banks_list
Create Date: 2026-11-29
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_period_indexes"
down_revision: str | None = "0004_banks_list"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_index(
        "ix_accruals_object_period", "accruals", ["object_id", "year", "month"]
    )
    op.create_index(
        "ix_accruals_service_period", "accruals", ["service_id", "year", "month"]
    )


def downgrade() -> None:
    op.drop_index("ix_accruals_service_period", table_name="accruals")
    op.drop_index("ix_accruals_object_period", table_name="accruals")
