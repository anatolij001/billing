"""Пометки периода: дата показаний, оплата, банк, квитанция; справочник банков.

Revision ID: 0002_period_marks
Revises: 0001_init
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_period_marks"
down_revision: str | None = "0001_init"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BANKS = ("ВТБ", "Сбербанк", "Т-Банк", "Альфа-Банк", "Наличные", "Другое")


def upgrade() -> None:
    op.add_column("accruals", sa.Column("readings_on", sa.Date(), nullable=True))
    op.add_column("accruals", sa.Column("paid_on", sa.Date(), nullable=True))
    op.add_column(
        "accruals", sa.Column("bank", sa.String(), nullable=False, server_default="")
    )
    op.add_column(
        "accruals",
        sa.Column("receipt", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    banks = sa.table(
        "banks",
        sa.column("name", sa.String()),
        sa.column("sort_order", sa.Integer()),
        sa.column("is_active", sa.Boolean()),
    )
    op.create_table(
        "banks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_banks_name", "banks", ["name"], unique=True)
    op.bulk_insert(
        banks,
        [
            {"name": name, "sort_order": index * 10, "is_active": True}
            for index, name in enumerate(BANKS)
        ],
    )


def downgrade() -> None:
    op.drop_index("ix_banks_name", table_name="banks")
    op.drop_table("banks")
    op.drop_column("accruals", "receipt")
    op.drop_column("accruals", "bank")
    op.drop_column("accruals", "paid_on")
    op.drop_column("accruals", "readings_on")
