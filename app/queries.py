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


def previous_accruals(
    session: Session, object_id: int, year: int, month: int
) -> dict[int, Accrual]:
    prev_year, prev_month = (year - 1, 12) if month == 1 else (year, month - 1)
    return period_accruals(session, object_id, prev_year, prev_month)


def readings_mismatches(session: Session, tolerance: Decimal = Decimal("0.0005")) -> list[dict]:
    """Где «Пред» периода не равен «Тек» предыдущего периода (по каждой услуге)."""
    result: list[dict] = []
    objects = session.exec(
        select(BillingObject).order_by(BillingObject.sort_order, BillingObject.id)
    )
    for obj in objects:
        titles = {service.id: service.title for service in object_services(session, obj.id)}
        statement = (
            select(Accrual)
            .where(Accrual.object_id == obj.id)
            .order_by(Accrual.service_id, Accrual.year, Accrual.month)
        )
        previous: dict[int, Accrual] = {}
        for accrual in session.exec(statement):
            earlier = previous.get(accrual.service_id)
            if (
                earlier is not None
                and accrual.prev is not None
                and earlier.cur is not None
                and abs(accrual.prev - earlier.cur) > tolerance
            ):
                result.append(
                    {
                        "object": obj.title,
                        "service": titles.get(accrual.service_id, ""),
                        "year": accrual.year,
                        "month": accrual.month,
                        "prev": accrual.prev,
                        "expected": earlier.cur,
                        "prev_year": earlier.year,
                        "prev_month": earlier.month,
                    }
                )
            previous[accrual.service_id] = accrual
    return result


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


def taxes_by_year(session: Session) -> list[tuple[int, list[Tax], dict[str, Decimal]]]:
    rows = list(session.exec(select(Tax).order_by(Tax.year.desc(), Tax.id)))
    grouped: dict[int, list[Tax]] = {}
    for row in rows:
        grouped.setdefault(row.year, []).append(row)
    result = []
    for year, items in sorted(grouped.items(), reverse=True):
        accrued = sum((item.accrued for item in items if item.accrued is not None), Decimal())
        paid = sum((item.paid for item in items if item.paid is not None), Decimal())
        result.append((year, items, {"accrued": accrued, "paid": paid, "rest": accrued - paid}))
    return result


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
