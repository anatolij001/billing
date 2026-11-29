"""Точность показаний и тарифа: 3 знака у количества, 4 у тарифа.

Revision ID: 0003_qty_rate_scale
Revises: 0002_period_marks
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_qty_rate_scale"
down_revision: str | None = "0002_period_marks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("accruals") as batch:
        for column in ("prev", "cur", "consumption"):
            batch.alter_column(
                column,
                type_=sa.Numeric(14, 3),
                existing_type=sa.Numeric(12, 2),
                existing_nullable=True,
            )
        batch.alter_column(
            "rate",
            type_=sa.Numeric(12, 4),
            existing_type=sa.Numeric(12, 2),
            existing_nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("accruals") as batch:
        for column in ("prev", "cur", "consumption"):
            batch.alter_column(
                column,
                type_=sa.Numeric(12, 2),
                existing_type=sa.Numeric(14, 3),
                existing_nullable=True,
            )
        batch.alter_column(
            "rate",
            type_=sa.Numeric(12, 2),
            existing_type=sa.Numeric(12, 4),
            existing_nullable=True,
        )
