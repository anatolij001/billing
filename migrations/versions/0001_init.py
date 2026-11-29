"""Начальная схема: объекты, услуги, начисления, оплаты, налоги, журнал.

Revision ID: 0001_init
Revises:
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0001_init"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

MONEY = sa.Numeric(12, 2)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("login", sa.String(), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False, server_default=""),
        sa.Column("password_hash", sa.String(), nullable=False, server_default=""),
        sa.Column("role", sa.String(), nullable=False, server_default="admin"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_login", "users", ["login"], unique=True)

    op.create_table(
        "objects",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("payer_line", sa.String(), nullable=False, server_default=""),
        sa.Column("address", sa.String(), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("owner_user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
    )
    op.create_index("ix_objects_code", "objects", ["code"], unique=True)

    op.create_table(
        "services",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("object_id", sa.Integer(), sa.ForeignKey("objects.id"), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("unit", sa.String(), nullable=False, server_default=""),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.UniqueConstraint("object_id", "code", name="uq_service_object_code"),
    )
    op.create_index("ix_services_object_id", "services", ["object_id"])

    op.create_table(
        "meters",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id"), nullable=False),
        sa.Column("account_no", sa.String(), nullable=False, server_default=""),
        sa.UniqueConstraint("service_id", name="uq_meter_service"),
    )
    op.create_index("ix_meters_service_id", "meters", ["service_id"])

    op.create_table(
        "accruals",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("object_id", sa.Integer(), sa.ForeignKey("objects.id"), nullable=False),
        sa.Column("service_id", sa.Integer(), sa.ForeignKey("services.id"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=False),
        sa.Column("prev", MONEY, nullable=True),
        sa.Column("cur", MONEY, nullable=True),
        sa.Column("consumption", MONEY, nullable=True),
        sa.Column("rate", MONEY, nullable=True),
        sa.Column("debt", MONEY, nullable=True),
        sa.Column("prior_due", MONEY, nullable=True),
        sa.Column("penalty", MONEY, nullable=True),
        sa.Column("amount", MONEY, nullable=True),
        sa.Column("paid", MONEY, nullable=True),
        sa.Column("rest", MONEY, nullable=True),
        sa.Column("reported_by", sa.String(), nullable=False, server_default=""),
        sa.Column("payment_method", sa.String(), nullable=False, server_default=""),
        sa.Column("note", sa.String(), nullable=False, server_default=""),
        sa.Column("source", sa.String(), nullable=False, server_default="manual"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("object_id", "service_id", "year", "month", name="uq_accrual_period"),
    )
    op.create_index("ix_accruals_object_id", "accruals", ["object_id"])
    op.create_index("ix_accruals_service_id", "accruals", ["service_id"])
    op.create_index("ix_accruals_year", "accruals", ["year"])

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("object_id", sa.Integer(), sa.ForeignKey("objects.id"), nullable=False),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("month", sa.Integer(), nullable=True),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("amount", MONEY, nullable=False),
        sa.Column("method", sa.String(), nullable=False, server_default=""),
        sa.Column("note", sa.String(), nullable=False, server_default=""),
        sa.Column("created_by", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_payments_object_id", "payments", ["object_id"])
    op.create_index("ix_payments_year", "payments", ["year"])

    op.create_table(
        "taxes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("year", sa.Integer(), nullable=False),
        sa.Column("payer", sa.String(), nullable=False, server_default=""),
        sa.Column("object_title", sa.String(), nullable=False, server_default=""),
        sa.Column("accrued", MONEY, nullable=True),
        sa.Column("paid", MONEY, nullable=True),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("note", sa.String(), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_taxes_year", "taxes", ["year"])

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("login", sa.String(), nullable=False, server_default=""),
        sa.Column("action", sa.String(), nullable=False, server_default=""),
        sa.Column("entity", sa.String(), nullable=False, server_default=""),
        sa.Column("entity_id", sa.String(), nullable=False, server_default=""),
        sa.Column("payload", sa.String(), nullable=False, server_default=""),
    )
    op.create_index("ix_audit_log_at", "audit_log", ["at"])


def downgrade() -> None:
    op.drop_table("audit_log")
    op.drop_table("taxes")
    op.drop_table("payments")
    op.drop_table("accruals")
    op.drop_table("meters")
    op.drop_table("services")
    op.drop_table("objects")
    op.drop_table("users")
