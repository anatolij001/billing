"""Сборка приложения."""

from decimal import Decimal
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.config import get_settings
from app.money import fmt, fmt_qty, fmt_rate
from app.routers import auth, pages, print_forms, pwa, taxes

BASE_DIR = Path(__file__).resolve().parent


def _num(value: object) -> str:
    """Число для input: без разрядов, запятая как разделитель."""
    if value is None or value == "":
        return ""
    return f"{Decimal(value):f}".replace(".", ",")



def create_app() -> FastAPI:
    settings = get_settings()
    settings.validate_for_prod()

    application = FastAPI(title=settings.app_name)
    application.add_middleware(
        SessionMiddleware,
        secret_key=settings.secret_key,
        session_cookie="billing_session",
        max_age=settings.session_max_age,
        same_site="lax",
        https_only=settings.cookie_secure,
    )
    application.state.templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
    application.state.templates.env.filters["num"] = _num
    application.state.templates.env.filters["sum"] = fmt
    application.state.templates.env.filters["qty"] = fmt_qty
    application.state.templates.env.filters["rate"] = fmt_rate
    application.state.templates.env.filters["money"] = fmt
    # Для полей ввода: пусто вместо «—».
    application.state.templates.env.filters["iqty"] = lambda v: "" if v is None else fmt_qty(v)
    application.state.templates.env.filters["irate"] = lambda v: "" if v is None else fmt_rate(v)
    application.state.templates.env.filters["imoney"] = lambda v: "" if v is None else fmt(v)
    application.state.static_dir = str(BASE_DIR / "static")
    application.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")

    @application.middleware("http")
    async def same_origin(request: Request, call_next):
        """POST только со своего origin: простая защита от CSRF."""
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            if origin:
                host = request.headers.get("host", "")
                if origin.split("://")[-1] != host:
                    return Response("cross-origin POST запрещён", status_code=403)
        return await call_next(request)

    @application.middleware("http")
    async def static_cache(request: Request, call_next):
        """Статика кешируется на 10 минут; разметка — всегда свежая."""
        response = await call_next(request)
        if request.url.path.startswith("/static/"):
            response.headers.setdefault("Cache-Control", "public, max-age=600")
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response

    @application.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    application.include_router(auth.router)
    application.include_router(pages.router)
    application.include_router(print_forms.router)
    application.include_router(taxes.router)
    application.include_router(pwa.router)
    return application


app = create_app()
