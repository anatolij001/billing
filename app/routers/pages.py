"""Страницы: сводка, ввод периода, оплаты, объекты, журнал."""

from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from app.audit import record
from app.db import get_session
from app.models import Accrual, Payment, User, month_title
from app.money import amount as calc_amount
from app.money import consumption as calc_consumption
from app.money import fmt as _fmt
from app.money import money, to_decimal
from app.queries import latest_period, object_periods, period_rows, period_total
from app.security import available_objects, get_current_user, get_object_for_user, require_admin

router = APIRouter()


def _previous_period(year: int, month: int) -> tuple[int, int]:
    if month == 1:
        return year - 1, 12
    return year, month - 1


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
    rows = []
    for obj in available_objects(session, user):
        periods = object_periods(session, obj.id)
        rows.append(
            {
                "object": obj,
                "total": period_total(session, obj.id, year, month),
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
    rows = []
    for service, accrual in period_rows(session, obj.id, year, month):
        computed = calc_amount(
            calc_consumption(
                accrual.prev if accrual else None, accrual.cur if accrual else None
            ),
            accrual.rate if accrual else None,
            accrual.debt if accrual else None,
            accrual.penalty if accrual else None,
        )
        rows.append(
            {
                "id": service.id,
                "title": service.title,
                "prev": accrual.prev if accrual else None,
                "cur": accrual.cur if accrual else None,
                "rate": accrual.rate if accrual else None,
                "debt": accrual.debt if accrual else None,
                "penalty": accrual.penalty if accrual else None,
                "amount": accrual.amount if accrual else None,
                "consumption": accrual.consumption if accrual else None,
                "override": bool(
                    accrual
                    and accrual.amount is not None
                    and computed is not None
                    and accrual.amount != computed
                ),
            }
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
            "total": period_total(session, obj.id, year, month),
            "saved": saved,
            "prev_year": prev_year,
            "prev_month": prev_month,
            "periods": object_periods(session, obj.id)[:12],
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
    changed = 0
    for service, accrual in period_rows(session, obj.id, year, month):
        prefix = str(service.id)
        prev = to_decimal(form.get(f"prev-{prefix}"))
        cur = to_decimal(form.get(f"cur-{prefix}"))
        rate = to_decimal(form.get(f"rate-{prefix}"))
        debt = to_decimal(form.get(f"debt-{prefix}"))
        penalty = to_decimal(form.get(f"penalty-{prefix}"))
        override = form.get(f"override-{prefix}") == "on"
        manual_amount = to_decimal(form.get(f"amount-{prefix}"))
        if all(value is None for value in (prev, cur, rate, debt, penalty)) and not override:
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
        accrual.reported_by = user.full_name or user.login
        session.add(accrual)
        changed += 1
    record(
        session,
        user,
        "save_period",
        "accrual",
        f"{obj.code}/{year}-{month:02d}",
        {"rows": changed},
    )
    session.commit()
    return RedirectResponse(f"/object/{obj.id}/{year}/{month}?saved=1", status_code=303)


@router.post("/calc", response_class=HTMLResponse)
async def calc_preview(request: Request, user: User = Depends(get_current_user)):
    del user
    form = await request.form()
    consumption = calc_consumption(to_decimal(form.get("prev")), to_decimal(form.get("cur")))
    total_value = calc_amount(
        consumption,
        to_decimal(form.get("rate")),
        to_decimal(form.get("debt")),
        to_decimal(form.get("penalty")),
    )
    html = (
        f'<span class="muted">{_fmt(consumption)}</span>'
        f' <strong>{_fmt(total_value)}</strong>'
    )
    return HTMLResponse(html)


@router.get("/payments", response_class=HTMLResponse)
def payments_page(
    request: Request,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    objects = available_objects(session, user)
    titles = {obj.id: obj.title for obj in objects}
    statement = select(Payment).order_by(Payment.created_at.desc()).limit(100)
    payments = list(session.exec(statement))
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
    paid_date = None
    if paid_on.strip():
        try:
            paid_date = date.fromisoformat(paid_on.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Дата в формате ГГГГ-ММ-ДД") from exc
    payment = Payment(
        object_id=obj.id,
        year=year,
        month=int(month) if month.strip() else None,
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


@router.get("/journal", response_class=HTMLResponse)
def journal_page(
    request: Request,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    from app.models import AuditLog

    statement = select(AuditLog).order_by(AuditLog.id.desc()).limit(200)
    entries = list(session.exec(statement))
    return request.app.state.templates.TemplateResponse(
        request, "journal.html", {"user": user, "entries": entries}
    )


