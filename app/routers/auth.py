from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from app.audit import record
from app.db import get_session
from app.models import User
from app.security import verify_password

router = APIRouter()


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    templates = request.app.state.templates
    return templates.TemplateResponse(request, "login.html", {"error": ""})


@router.post("/login", response_class=HTMLResponse)
def login(
    request: Request,
    login: str = Form(...),
    password: str = Form(...),
    session: Session = Depends(get_session),
):
    templates = request.app.state.templates
    user = session.exec(select(User).where(User.login == login.strip())).first()
    if user is None or not user.is_active or not verify_password(user.password_hash, password):
        return templates.TemplateResponse(
            request, "login.html", {"error": "Неверный логин или пароль"}, status_code=401
        )
    request.session["user_id"] = user.id
    record(session, user, "login", "user", user.id)
    session.commit()
    return RedirectResponse("/", status_code=303)


@router.post("/logout")
def logout(request: Request, session: Session = Depends(get_session)):
    user_id = request.session.get("user_id")
    if user_id:
        user = session.get(User, user_id)
        record(session, user, "logout", "user", user_id)
        session.commit()
    request.session.clear()
    return RedirectResponse("/login", status_code=303)
