from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session

from app.audit import record
from app.db import get_session
from app.models import Tax, User
from app.money import fmt, money, to_decimal
from app.queries import taxes_by_year
from app.security import get_current_user, require_admin

router = APIRouter()


@router.get("/taxes", response_class=HTMLResponse)
def taxes_page(
    request: Request,
    edit: int | None = None,
    user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
):
    edit_tax = session.get(Tax, edit) if edit else None
    return request.app.state.templates.TemplateResponse(
        request,
        "taxes.html",
        {
            "user": user,
            "groups": taxes_by_year(session),
            "edit_tax": edit_tax,
            "fmt": fmt,
            "today": date.today().isoformat(),
        },
    )


def _tax_fields(accrued: str, paid: str, paid_on: str) -> tuple:
    accrued_value = to_decimal(accrued)
    paid_value = to_decimal(paid)
    paid_date = None
    if paid_on.strip():
        try:
            paid_date = date.fromisoformat(paid_on.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Дата в формате ГГГГ-ММ-ДД") from exc
    return money(accrued_value), money(paid_value), paid_date


@router.post("/taxes")
def create_tax(
    year: int = Form(...),
    payer: str = Form(""),
    object_title: str = Form(""),
    accrued: str = Form(""),
    paid: str = Form(""),
    paid_on: str = Form(""),
    note: str = Form(""),
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    accrued_value, paid_value, paid_date = _tax_fields(accrued, paid, paid_on)
    tax = Tax(
        year=year,
        payer=payer.strip()[:200],
        object_title=object_title.strip()[:200],
        accrued=accrued_value,
        paid=paid_value,
        paid_on=paid_date,
        note=note.strip()[:500],
    )
    session.add(tax)
    session.flush()
    record(session, user, "tax", "tax", tax.id, {"year": year})
    session.commit()
    return RedirectResponse("/taxes", status_code=303)


@router.post("/taxes/{tax_id}")
def update_tax(
    tax_id: int,
    year: int = Form(...),
    payer: str = Form(""),
    object_title: str = Form(""),
    accrued: str = Form(""),
    paid: str = Form(""),
    paid_on: str = Form(""),
    note: str = Form(""),
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    tax = session.get(Tax, tax_id)
    if tax is None:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    accrued_value, paid_value, paid_date = _tax_fields(accrued, paid, paid_on)
    tax.year = year
    tax.payer = payer.strip()[:200]
    tax.object_title = object_title.strip()[:200]
    tax.accrued = accrued_value
    tax.paid = paid_value
    tax.paid_on = paid_date
    tax.note = note.strip()[:500]
    session.add(tax)
    record(session, user, "tax_update", "tax", tax_id, {"year": year})
    session.commit()
    return RedirectResponse("/taxes", status_code=303)


@router.post("/taxes/{tax_id}/delete")
def delete_tax(
    tax_id: int,
    user: User = Depends(require_admin),
    session: Session = Depends(get_session),
):
    tax = session.get(Tax, tax_id)
    if tax is None:
        raise HTTPException(status_code=404, detail="Запись не найдена")
    record(session, user, "tax_delete", "tax", tax_id, {"year": tax.year})
    session.delete(tax)
    session.commit()
    return RedirectResponse("/taxes", status_code=303)
