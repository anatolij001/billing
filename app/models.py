"""Схема базы: объекты, услуги, показания, начисления, оплаты, налоги, журнал."""

from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import Column, Index, Numeric, UniqueConstraint
from sqlmodel import Field, SQLModel

MONTHS = (
    "январь",
    "февраль",
    "март",
    "апрель",
    "май",
    "июнь",
    "июль",
    "август",
    "сентябрь",
    "октябрь",
    "ноябрь",
    "декабрь",
)

ROLES = ("admin", "owner")
MONEY = Numeric(12, 2)
QTY = Numeric(14, 3)
RATE = Numeric(12, 4)


def month_title(month: int) -> str:
    return MONTHS[month - 1]


def period_title(year: int, month: int) -> str:
    return f"{month_title(month)} {year}"


class User(SQLModel, table=True):
    __tablename__ = "users"

    id: int | None = Field(default=None, primary_key=True)
    login: str = Field(index=True, unique=True)
    full_name: str = ""
    password_hash: str = ""
    role: str = Field(default="admin")
    is_active: bool = True
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class BillingObject(SQLModel, table=True):
    """Объект учёта: квартира, дом, аренда."""

    __tablename__ = "objects"

    id: int | None = Field(default=None, primary_key=True)
    code: str = Field(index=True, unique=True)
    title: str
    payer_line: str = ""
    address: str = ""
    sort_order: int = 0
    owner_user_id: int | None = Field(default=None, foreign_key="users.id")


class Service(SQLModel, table=True):
    """Строка услуги внутри объекта: СВЕТ, ГАЗ, ВОДА, МУСОР, капремонт, аренда…"""

    __tablename__ = "services"
    __table_args__ = (UniqueConstraint("object_id", "code", name="uq_service_object_code"),)

    id: int | None = Field(default=None, primary_key=True)
    object_id: int = Field(foreign_key="objects.id", index=True)
    code: str
    title: str
    unit: str = ""
    sort_order: int = 0


class Meter(SQLModel, table=True):
    __tablename__ = "meters"
    __table_args__ = (UniqueConstraint("service_id", name="uq_meter_service"),)

    id: int | None = Field(default=None, primary_key=True)
    service_id: int = Field(foreign_key="services.id", index=True)
    account_no: str = ""


class Bank(SQLModel, table=True):
    """Справочник банков для оплаты ЖКХ."""

    __tablename__ = "banks"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(index=True, unique=True)
    sort_order: int = 0
    is_active: bool = True


class Accrual(SQLModel, table=True):
    """Начисление по услуге за период. Показания и суммы — снимок, не ссылки."""
    __tablename__ = "accruals"
    __table_args__ = (
        UniqueConstraint("object_id", "service_id", "year", "month", name="uq_accrual_period"),
        Index("ix_accruals_object_period", "object_id", "year", "month"),
        Index("ix_accruals_service_period", "service_id", "year", "month"),
    )

    id: int | None = Field(default=None, primary_key=True)
    object_id: int = Field(foreign_key="objects.id", index=True)
    service_id: int = Field(foreign_key="services.id", index=True)
    year: int = Field(index=True)
    month: int

    prev: Decimal | None = Field(default=None, sa_column=Column(QTY, nullable=True))
    cur: Decimal | None = Field(default=None, sa_column=Column(QTY, nullable=True))
    consumption: Decimal | None = Field(default=None, sa_column=Column(QTY, nullable=True))
    rate: Decimal | None = Field(default=None, sa_column=Column(RATE, nullable=True))
    debt: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))
    prior_due: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))
    penalty: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))
    amount: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))
    paid: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))
    rest: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))

    reported_by: str = ""
    readings_on: date | None = None
    paid_on: date | None = None
    bank: str = ""
    receipt: bool = False
    payment_method: str = ""
    note: str = ""
    source: str = Field(default="manual")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Payment(SQLModel, table=True):
    __tablename__ = "payments"

    id: int | None = Field(default=None, primary_key=True)
    object_id: int = Field(foreign_key="objects.id", index=True)
    year: int = Field(index=True)
    month: int | None = None
    paid_on: date | None = None
    amount: Decimal = Field(default=Decimal("0.00"), sa_column=Column(MONEY, nullable=False))
    method: str = ""
    note: str = ""
    created_by: int | None = Field(default=None, foreign_key="users.id")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Tax(SQLModel, table=True):
    __tablename__ = "taxes"

    id: int | None = Field(default=None, primary_key=True)
    year: int = Field(index=True)
    payer: str = ""
    object_title: str = ""
    accrued: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))
    paid: Decimal | None = Field(default=None, sa_column=Column(MONEY, nullable=True))
    paid_on: date | None = None
    note: str = ""
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class AuditLog(SQLModel, table=True):
    __tablename__ = "audit_log"

    id: int | None = Field(default=None, primary_key=True)
    at: datetime = Field(default_factory=lambda: datetime.now(UTC), index=True)
    user_id: int | None = Field(default=None, foreign_key="users.id")
    login: str = ""
    action: str = ""
    entity: str = ""
    entity_id: str = ""
    payload: str = ""
