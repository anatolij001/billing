"""Запросы к базе для страниц: периоды, строки, итоги."""

from datetime import date
from decimal import Decimal

from sqlmodel import Session, select

from app.models import Accrual, Bank, BillingObject, Payment, Service, Tax


def object_services(session: Session, object_id: int) -> list[Service]:
    statement = (
        select(Service)
        .where(Service.object_id == object_id)
        .order_by(Service.sort_order, Service.id)
    )
    return list(session.exec(statement))


def period_accruals(
    session: Session, object_id: int, year: int, month: int
) -> dict[int, Accrual]:
    statement = select(Accrual).where(
        Accrual.object_id == object_id,
        Accrual.year == year,
        Accrual.month == month,
    )
    return {accrual.service_id: accrual for accrual in session.exec(statement)}


def active_banks(session: Session) -> list[Bank]:
    statement = (
        select(Bank)
        .where(Bank.is_active.is_(True))
        .order_by(Bank.sort_order, Bank.name)
    )
    return list(session.exec(statement))


def period_rows(
    session: Session, object_id: int, year: int, month: int
) -> list[tuple[Service, Accrual | None]]:
    existing = period_accruals(session, object_id, year, month)
    return [(service, existing.get(service.id)) for service in object_services(session, object_id)]


def period_total(session: Session, object_id: int, year: int, month: int) -> Decimal:
    total = Decimal("0.00")
    for accrual in period_accruals(session, object_id, year, month).values():
        if accrual.amount is not None:
            total += accrual.amount
    return total


def object_periods(session: Session, object_id: int) -> list[tuple[int, int]]:
    statement = select(Accrual.year, Accrual.month).where(Accrual.object_id == object_id)
    periods = {(row[0], row[1]) for row in session.exec(statement)}
    return sorted(periods, reverse=True)


def latest_period(session: Session) -> tuple[int, int]:
    statement = select(Accrual.year, Accrual.month)
    periods = {(row[0], row[1]) for row in session.exec(statement)}
    if not periods:
        today = date.today()
        return today.year, today.month
    return max(periods)


def payments_for(
    session: Session, object_id: int, year: int, month: int | None
) -> list[Payment]:
    statement = select(Payment).where(Payment.object_id == object_id)
    if month is None:
        statement = statement.where(Payment.year == year, Payment.month.is_(None))
    else:
        statement = statement.where(Payment.year == year, Payment.month == month)
    return list(session.exec(statement.order_by(Payment.paid_on, Payment.id)))


def taxes_by_year(session: Session) -> list[tuple[int, list[Tax]]]:
    rows = list(session.exec(select(Tax).order_by(Tax.year.desc(), Tax.id)))
    grouped: dict[int, list[Tax]] = {}
    for row in rows:
        grouped.setdefault(row.year, []).append(row)
    return sorted(grouped.items(), reverse=True)


def objects_with_data(
    session: Session, year: int, month: int
) -> list[tuple[BillingObject, list[tuple[Service, Accrual]]]]:
    objects = list(
        session.exec(select(BillingObject).order_by(BillingObject.sort_order, BillingObject.id))
    )
    result = []
    for obj in objects:
        accruals = period_accruals(session, obj.id, year, month)
        rows = []
        for service in object_services(session, obj.id):
            accrual = accruals.get(service.id)
            if accrual is not None and (accrual.amount is not None or accrual.prev is not None):
                rows.append((service, accrual))
        if rows:
            result.append((obj, rows))
    return result
