"""Справочник банков: ВТБ, Райффайзен, Сбер, БСПб (и «Свой…» в интерфейсе).

Revision ID: 0004_banks_list
Revises: 0003_qty_rate_scale
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_banks_list"
down_revision: str | None = "0003_qty_rate_scale"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

BANKS = (("ВТБ", 10), ("Райффайзен", 20), ("Сбер", 30), ("БСПб", 40))


def upgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("UPDATE banks SET is_active = false"))
    connection.execute(sa.text("UPDATE accruals SET bank = 'Сбер' WHERE bank = 'Сбербанк'"))
    existing = {row[0] for row in connection.execute(sa.text("SELECT name FROM banks"))}
    for name, order in BANKS:
        if name in existing:
            connection.execute(
                sa.text(
                    "UPDATE banks SET sort_order = :order, is_active = true"
                    " WHERE name = :name"
                ),
                {"order": order, "name": name},
            )
        else:
            connection.execute(
                sa.text(
                    "INSERT INTO banks (name, sort_order, is_active)"
                    " VALUES (:name, :order, true)"
                ),
                {"name": name, "order": order},
            )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(
        sa.text("DELETE FROM banks WHERE name IN ('Райффайзен', 'Сбер', 'БСПб')")
    )
