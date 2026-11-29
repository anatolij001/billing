"""Печатная форма: сводный расчёт за месяц, как «Общий расчет - Распечатать.ods»."""

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlmodel import Session

from app.db import get_session
from app.models import Accrual, BillingObject, Service, User, month_title
from app.money import fmt as fmt_money
from app.money import fmt_qty, fmt_rate
from app.queries import objects_with_data, payments_for, period_rows
from app.security import get_current_user, get_object_for_user

router = APIRouter()


def _payment_line(session: Session, obj: BillingObject, year: int, month: int) -> str:
    payments = payments_for(session, obj.id, year, month)
    if not payments:
        return ""
    payment = payments[-1]
    if payment.paid_on is None:
        return ""
    method = payment.method or "ВТБ"
    return f"Оплачено {payment.paid_on:%d.%m.%Y} через {method}"


def _rows_with_data(
    session: Session, obj: BillingObject, year: int, month: int
) -> list[tuple[Service, Accrual]]:
    rows: list[tuple[Service, Accrual]] = []
    for service, accrual in period_rows(session, obj.id, year, month):
        if accrual is None:
            continue
        if accrual.amount is None and accrual.prev is None:
            continue
        rows.append((service, accrual))
    return rows


def _block(
    session: Session,
    obj: BillingObject,
    rows: list[tuple[Service, Accrual]],
    year: int,
    month: int,
) -> dict:
    total = sum((accrual.amount for _, accrual in rows if accrual.amount is not None), Decimal())
    payer = obj.payer_line or obj.title
    address = obj.address.strip()
    if address and address.lower() not in payer.lower():
        payer = f"{payer}, {address}"
    return {
        "object": obj,
        "payer": payer,
        "rows": rows,
        "total": total,
        "payment_line": _payment_line(session, obj, year, month),
    }


def _render(request: Request, year: int, month: int, blocks: list[dict]) -> HTMLResponse:
    return request.app.state.templates.TemplateResponse(
        request,
        "print.html",
        {
            "year": year,
            "month": month,
            "month_title": month_title(month),
            "blocks": blocks,
            "fmt": fmt_money,
        },
    )


@router.get("/print/{year}/{month}", response_class=HTMLResponse)
def print_all(
    request: Request,
    year: int,
    month: int,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    if not 1 <= month <= 12:
        raise HTTPException(status_code=404, detail="Нет такого месяца")
    blocks = [
        _block(session, obj, rows, year, month)
        for obj, rows in objects_with_data(session, year, month)
    ]
    return _render(request, year, month, blocks)


@router.get("/print/object/{object_id}/{year}/{month}", response_class=HTMLResponse)
def print_object(
    request: Request,
    object_id: int,
    year: int,
    month: int,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    obj = get_object_for_user(session, user, object_id)
    if not 1 <= month <= 12:
        raise HTTPException(status_code=404, detail="Нет такого месяца")
    rows = _rows_with_data(session, obj, year, month)
    if not rows:
        raise HTTPException(status_code=404, detail="За этот месяц данных нет")
    return _render(request, year, month, [_block(session, obj, rows, year, month)])


@router.get("/export/{year}/{month}.csv")
def export_csv(
    year: int,
    month: int,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    """Сводный расчёт за месяц в CSV (Excel: разделитель ;, десятичная запятая)."""
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(
        ["Объект", "Услуга", "Месяц", "Год", "Пред", "Тек", "Расход", "Тариф", "Сумма"]
    )
    for obj, rows in objects_with_data(session, year, month):
        for service, accrual in rows:
            writer.writerow(
                [
                    obj.title,
                    service.title,
                    month_title(month),
                    year,
                    _csv_number(accrual.prev, fmt_qty),
                    _csv_number(accrual.cur, fmt_qty),
                    _csv_number(accrual.consumption, fmt_qty),
                    _csv_number(accrual.rate, fmt_rate),
                    _csv_number(accrual.amount, fmt_money),
                ]
            )
    data = "\ufeff" + buffer.getvalue()
    filename = f"billing-{year}-{month:02d}.csv"
    return Response(
        content=data.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _csv_number(value: Decimal | None, formatter) -> str:
    if value is None:
        return ""
    return formatter(value)
