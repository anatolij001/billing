"""Страницы: сводка, ввод периода, оплаты, объекты, журнал."""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from app.audit import record
from app.db import get_session
from app.models import Accrual, Payment, User, month_title
from app.money import amount as calc_amount
from app.money import consumption as calc_consumption
from app.money import fmt as _fmt
from app.money import money, round_qty, round_rate, to_decimal
from app.queries import (
    active_banks,
    latest_period,
    object_periods,
    payments_for,
    period_accruals,
    period_rows,
    period_total,
    previous_accruals,
    readings_mismatches,
)
from app.security import available_objects, get_current_user, get_object_for_user, require_admin

router = APIRouter()


def _previous_period(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


def _next_period(year: int, month: int) -> tuple[int, int]:
    if month == 12:
        return year + 1, 1
    return year, month + 1


def _form_date(value: str | None) -> date | None:
    if not value or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _ensure_bank(session: Session, name: str) -> str:
    """Возвращает название банка, создавая его в справочнике при необходимости."""
    from app.models import Bank

    clean = (name or "").strip()[:100]
    if not clean:
        return ""
    existing = session.exec(select(Bank).where(Bank.name == clean)).first()
    if existing is None:
        session.add(Bank(name=clean, sort_order=1000))
        session.flush()
    elif not existing.is_active:
        existing.is_active = True
        session.add(existing)
    return clean


@router.get("/", response_class=HTMLResponse)
def dashboard(
    request: Request,
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    if year is None or month is None or not 1 <= month <= 12:
        year, month = latest_period(session)
    prev_year, prev_month = _previous_period(year, month)
    next_year, next_month = _next_period(year, month)
    rows = []
    for obj in available_objects(session, user):
        periods = object_periods(session, obj.id)
        charged = period_total(session, obj.id, year, month)
        paid = sum(
            (payment.amount for payment in payments_for(session, obj.id, year, month)), Decimal()
        )
        rows.append(
            {
                "object": obj,
                "total": charged,
                "paid": paid,
                "debt": charged - paid,
                "periods": periods[:6],
                "has_data": bool(periods),
            }
        )
    return request.app.state.templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "user": user,
            "rows": rows,
            "year": year,
            "month": month,
            "month_title": month_title(month),
            "prev_year": prev_year,
            "prev_month": prev_month,
            "next_year": next_year,
            "next_month": next_month,
            "next_month_title": month_title(next_month),
            "fmt": _fmt,
        },
    )


@router.get("/object/{object_id}/{year}/{month}", response_class=HTMLResponse)
def period_page(
    request: Request,
    object_id: int,
    year: int,
    month: int,
    saved: int = 0,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    obj = get_object_for_user(session, user, object_id)
    if not 1 <= month <= 12:
        raise HTTPException(status_code=404, detail="Нет такого месяца")
    prev_year, prev_month = _previous_period(year, month)
    next_year, next_month = _next_period(year, month)
    rows = []
    earlier = previous_accruals(session, obj.id, year, month)
    for service, accrual in period_rows(session, obj.id, year, month):
        computed = calc_amount(
            calc_consumption(
                accrual.prev if accrual else None, accrual.cur if accrual else None
            ),
            accrual.rate if accrual else None,
            accrual.debt if accrual else None,
            accrual.penalty if accrual else None,
        )
        previous = earlier.get(service.id)
        rows.append(
            {
                "id": service.id,
                "title": service.title,
                "prev": accrual.prev if accrual else None,
                "cur": accrual.cur if accrual else None,
                "prev_expected": previous.cur if previous else None,
                "rate": accrual.rate if accrual else None,
                "debt": accrual.debt if accrual else None,
                "penalty": accrual.penalty if accrual else None,
                "amount": accrual.amount if accrual else None,
                "consumption": accrual.consumption if accrual else None,
                "readings_on": accrual.readings_on if accrual else None,
                "paid": accrual.paid if accrual else None,
                "paid_on": accrual.paid_on if accrual else None,
                "bank": accrual.bank if accrual else "",
                "receipt": bool(accrual.receipt) if accrual else False,
                "override": bool(
                    accrual
                    and accrual.amount is not None
                    and computed is not None
                    and accrual.amount != computed
                ),
            }
        )
    charged = period_total(session, obj.id, year, month)
    paid_total = sum(
        (payment.amount for payment in payments_for(session, obj.id, year, month)), Decimal()
    )
    return request.app.state.templates.TemplateResponse(
        request,
        "period.html",
        {
            "user": user,
            "object": obj,
            "rows": rows,
            "year": year,
            "month": month,
            "month_title": month_title(month),
            "total": charged,
            "paid_total": paid_total,
            "debt": charged - paid_total,
            "saved": saved,
            "prev_year": prev_year,
            "prev_month": prev_month,
            "next_year": next_year,
            "next_month": next_month,
            "next_month_title": month_title(next_month),
            "periods": object_periods(session, obj.id)[:12],
            "banks": active_banks(session),
            "fmt": _fmt,
        },
    )


@router.post("/object/{object_id}/{year}/{month}")
async def save_period(
    request: Request,
    object_id: int,
    year: int,
    month: int,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    obj = get_object_for_user(session, user, object_id)
    form = await request.form()
    earlier = previous_accruals(session, obj.id, year, month)
    changed = 0
    mismatched = 0
    for service, accrual in period_rows(session, obj.id, year, month):
        prefix = str(service.id)
        prev = round_qty(to_decimal(form.get(f"prev-{prefix}")))
        cur = round_qty(to_decimal(form.get(f"cur-{prefix}")))
        rate = round_rate(to_decimal(form.get(f"rate-{prefix}")))
        debt = money(to_decimal(form.get(f"debt-{prefix}")))
        penalty = money(to_decimal(form.get(f"penalty-{prefix}")))
        override = form.get(f"override-{prefix}") == "on"
        manual_amount = to_decimal(form.get(f"amount-{prefix}"))
        paid = money(to_decimal(form.get(f"paid-{prefix}")))
        readings_on = _form_date(form.get(f"readings_on-{prefix}"))
        paid_on = _form_date(form.get(f"paid_on-{prefix}"))
        bank = str(form.get(f"bank-{prefix}") or "").strip()[:100]
        bank_new = str(form.get(f"bank_new-{prefix}") or "").strip()
        receipt = form.get(f"receipt-{prefix}") == "on"

        previous = earlier.get(service.id)
        expected_prev = previous.cur if previous is not None else None
        if prev is None and expected_prev is not None:
            prev = expected_prev
        if (
            prev is not None
            and expected_prev is not None
            and abs(prev - expected_prev) > Decimal("0.0005")
        ):
            mismatched += 1
        if bank == "__custom__" or (not bank and bank_new):
            bank = _ensure_bank(session, bank_new)

        marks = (readings_on, paid_on, bank, paid)
        if (
            all(value is None for value in (prev, cur, rate, debt, penalty))
            and not override
            and all(value in (None, "") for value in marks)
            and not receipt
        ):
            continue
        consumption = calc_consumption(prev, cur)
        total_value = manual_amount if override else calc_amount(consumption, rate, debt, penalty)
        if accrual is None:
            accrual = Accrual(
                object_id=obj.id, service_id=service.id, year=year, month=month, source="manual"
            )
        accrual.prev = prev
        accrual.cur = cur
        accrual.consumption = consumption
        accrual.rate = rate
        accrual.debt = debt
        accrual.penalty = penalty
        accrual.amount = total_value
        accrual.paid = paid
        accrual.readings_on = readings_on
        accrual.paid_on = paid_on
        accrual.bank = bank
        accrual.receipt = receipt
        if not accrual.reported_by:
            accrual.reported_by = user.full_name or user.login
        session.add(accrual)
        changed += 1
    record(
        session,
        user,
        "save_period",
        "accrual",
        f"{obj.code}/{year}-{month:02d}",
        {"rows": changed, "prev_mismatch": mismatched},
    )
    session.commit()
    return RedirectResponse(f"/object/{obj.id}/{year}/{month}?saved=1", status_code=303)


@router.post("/object/{object_id}/{year}/{month}/next")
def create_next_period(
    object_id: int,
    year: int,
    month: int,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Готовит период-следующий: Пред = Тек текущего периода."""
    obj = get_object_for_user(session, user, object_id)
    next_year, next_month = _next_period(year, month)
    existing = period_accruals(session, obj.id, next_year, next_month)
    created = 0
    if not existing:
        for service, accrual in period_rows(session, obj.id, year, month):
            row = Accrual(
                object_id=obj.id,
                service_id=service.id,
                year=next_year,
                month=next_month,
                source="carry",
            )
            if accrual is not None:
                row.prev = accrual.cur
                row.rate = accrual.rate
            session.add(row)
            created += 1
        record(
            session,
            user,
            "period_create",
            "accrual",
            f"{obj.code}/{next_year}-{next_month:02d}",
            {"rows": created},
        )
        session.commit()
    return RedirectResponse(
        f"/object/{obj.id}/{next_year}/{next_month}", status_code=303
    )


@router.get("/checks/readings", response_class=HTMLResponse)
def readings_check(
    request: Request,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    rows = readings_mismatches(session)
    return request.app.state.templates.TemplateResponse(
        request,
        "checks.html",
        {"user": user, "rows": rows, "fmt": _fmt},
    )


@router.get("/payments", response_class=HTMLResponse)
def payments_page(
    request: Request,
    object_id: int | None = None,
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    objects = available_objects(session, user)
    titles = {obj.id: obj.title for obj in objects}
    statement = select(Payment).order_by(Payment.created_at.desc())
    if object_id:
        statement = statement.where(Payment.object_id == object_id)
    if year:
        statement = statement.where(Payment.year == year)
    if month:
        statement = statement.where(Payment.month == month)
    payments = list(session.exec(statement.limit(200)))
    total_paid = sum((payment.amount for payment in payments), Decimal())

    remaining = None
    charged = None
    if object_id and year and month and 1 <= month <= 12:
        charged = period_total(session, object_id, year, month)
        period_paid = sum(
            (payment.amount for payment in payments_for(session, object_id, year, month)),
            Decimal(),
        )
        remaining = charged - period_paid

    return request.app.state.templates.TemplateResponse(
        request,
        "payments.html",
        {
            "user": user,
            "objects": objects,
            "payments": payments,
            "titles": titles,
            "fmt": _fmt,
            "today": date.today().isoformat(),
            "filter_object": object_id,
            "filter_year": year,
            "filter_month": month,
            "total_paid": total_paid,
            "charged": charged,
            "remaining": remaining,
            "months": range(1, 13),
        },
    )


@router.post("/payments")
def create_payment(
    object_id: int = Form(...),
    year: int = Form(...),
    month: str = Form(""),
    paid_on: str = Form(""),
    amount: str = Form(...),
    method: str = Form("ВТБ"),
    note: str = Form(""),
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    obj = get_object_for_user(session, user, object_id)
    value = to_decimal(amount)
    if value is None:
        raise HTTPException(status_code=400, detail="Сумма не число")
    month_value = None
    if month.strip():
        try:
            month_value = int(month)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Месяц — число 1..12") from exc
        if not 1 <= month_value <= 12:
            raise HTTPException(status_code=400, detail="Месяц — число 1..12")
    paid_date = None
    if paid_on.strip():
        try:
            paid_date = date.fromisoformat(paid_on.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Дата в формате ГГГГ-ММ-ДД") from exc
    payment = Payment(
        object_id=obj.id,
        year=year,
        month=month_value,
        paid_on=paid_date,
        amount=money(value),
        method=method.strip()[:100],
        note=note.strip()[:500],
        created_by=user.id,
    )
    session.add(payment)
    session.flush()
    record(
        session,
        user,
        "payment",
        "payment",
        payment.id,
        {"object": obj.code, "period": f"{year}-{month}", "amount": str(payment.amount)},
    )
    session.commit()
    return RedirectResponse("/payments", status_code=303)


@router.post("/payments/{payment_id}/delete")
def delete_payment(
    payment_id: int,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    payment = session.get(Payment, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="Оплата не найдена")
    record(session, user, "payment_delete", "payment", payment_id, {"amount": str(payment.amount)})
    session.delete(payment)
    session.commit()
    return RedirectResponse("/payments", status_code=303)


@router.get("/admin/objects", response_class=HTMLResponse)
def objects_page(
    request: Request,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    objects = available_objects(session, user)
    return request.app.state.templates.TemplateResponse(
        request, "objects.html", {"user": user, "objects": objects}
    )


@router.post("/admin/objects/{object_id}")
def update_object(
    object_id: int,
    title: str = Form(...),
    address: str = Form(""),
    payer_line: str = Form(""),
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    obj = get_object_for_user(session, user, object_id)
    obj.title = title.strip()[:200]
    obj.address = address.strip()[:300]
    obj.payer_line = payer_line.strip()[:300]
    session.add(obj)
    record(session, user, "object_update", "object", obj.id, {"title": obj.title})
    session.commit()
    return RedirectResponse("/admin/objects", status_code=303)


@router.get("/admin/banks", response_class=HTMLResponse)
def banks_page(
    request: Request,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.models import Bank

    banks = list(session.exec(select(Bank).order_by(Bank.sort_order, Bank.name)))
    return request.app.state.templates.TemplateResponse(
        request, "banks.html", {"user": user, "banks": banks}
    )


@router.post("/admin/banks")
def add_bank(
    name: str = Form(...),
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.models import Bank

    clean = name.strip()[:100]
    if not clean:
        raise HTTPException(status_code=400, detail="Пустое название")
    existing = session.exec(select(Bank).where(Bank.name == clean)).first()
    if existing is None:
        session.add(Bank(name=clean, sort_order=1000))
        record(session, user, "bank_add", "bank", clean)
        session.commit()
    return RedirectResponse("/admin/banks", status_code=303)


@router.post("/admin/banks/{bank_id}/toggle")
def toggle_bank(
    bank_id: int,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.models import Bank

    bank = session.get(Bank, bank_id)
    if bank is None:
        raise HTTPException(status_code=404, detail="Банк не найден")
    bank.is_active = not bank.is_active
    session.add(bank)
    record(session, user, "bank_toggle", "bank", bank_id, {"active": bank.is_active})
    session.commit()
    return RedirectResponse("/admin/banks", status_code=303)


@router.get("/journal", response_class=HTMLResponse)
def journal_page(
    request: Request,
    action: str = "",
    login: str = "",
    page: int = 1,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from sqlalchemy import func

    from app.models import AuditLog

    per_page = 50
    page = max(page, 1)
    filters = []
    if action:
        filters.append(AuditLog.action == action)
    if login:
        filters.append(AuditLog.login == login)

    total_statement = select(func.count()).select_from(AuditLog)
    for condition in filters:
        total_statement = total_statement.where(condition)
    total = int(session.exec(total_statement).one())

    statement = select(AuditLog).order_by(AuditLog.id.desc())
    for condition in filters:
        statement = statement.where(condition)
    entries = list(session.exec(statement.offset((page - 1) * per_page).limit(per_page)))

    actions = sorted(row for row in session.exec(select(AuditLog.action).distinct()) if row)
    logins = sorted(row for row in session.exec(select(AuditLog.login).distinct()) if row)

    return request.app.state.templates.TemplateResponse(
        request,
        "journal.html",
        {
            "user": user,
            "entries": entries,
            "actions": actions,
            "logins": logins,
            "filter_action": action,
            "filter_login": login,
            "page": page,
            "pages": max((total + per_page - 1) // per_page, 1),
            "total": total,
        },
    )


