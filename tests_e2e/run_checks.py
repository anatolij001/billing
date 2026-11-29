"""E2E-проверки интерфейса на вымышленных данных (Playwright + системный Chromium).

Запуск: scripts/e2e.sh   (или uv run --with playwright python tests_e2e/run_checks.py)
Рабочую базу и рабочие данные не трогает: поднимает uvicorn на временной SQLite.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = Path(__file__).resolve().parent / "artifacts"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
LOGIN = "e2e"
PASSWORD = "e2e-password-123"
CHROMIUM = "/usr/bin/chromium"

results: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    results.append((name, bool(condition), detail))
    mark = "OK  " if condition else "FAIL"
    print(f"[{mark}] {name}{(' — ' + detail) if detail else ''}")


def seed(database: Path) -> tuple[int, int]:
    sys.path.insert(0, str(ROOT))
    from datetime import date

    from sqlmodel import Session, SQLModel, create_engine

    from app.models import Accrual, Bank, BillingObject, Payment, Service, User
    from app.security import hash_password

    engine = create_engine(f"sqlite:///{database}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        admin = User(
            login=LOGIN,
            full_name="Тестовый Админ",
            role="admin",
            password_hash=hash_password(PASSWORD),
        )
        session.add(admin)
        obj = BillingObject(
            code="e2e",
            title="Тестовый объект",
            payer_line="Тестов Т.Т., ул. Тестовая 1",
            address="ул. Тестовая 1",
        )
        session.add(obj)
        session.flush()
        light = Service(object_id=obj.id, code="svet", title="СВЕТ", sort_order=10)
        water = Service(object_id=obj.id, code="voda", title="ВОДА", sort_order=20)
        session.add(light)
        session.add(water)
        session.flush()
        for order, name in enumerate(("ВТБ", "Райффайзен", "Сбер", "БСПб"), start=1):
            session.add(Bank(name=name, sort_order=order * 10))
        session.add(
            Accrual(
                object_id=obj.id,
                service_id=light.id,
                year=2026,
                month=11,
                prev=Decimal("100"),
                cur=Decimal("114"),
                consumption=Decimal("14"),
                rate=Decimal("6.53"),
                amount=Decimal("91.42"),
            )
        )
        session.add(
            Accrual(
                object_id=obj.id,
                service_id=water.id,
                year=2026,
                month=11,
                prev=Decimal("10"),
                cur=Decimal("12"),
                consumption=Decimal("2"),
                rate=Decimal("55.32"),
                amount=Decimal("110.64"),
            )
        )
        session.add(
            Payment(
                object_id=obj.id,
                year=2026,
                month=11,
                paid_on=date(2026, 12, 10),
                amount=Decimal("200.00"),
                method="ВТБ",
            )
        )
        session.commit()
        return obj.id, light.id


def main() -> int:
    from playwright.sync_api import sync_playwright

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    tmp = Path(__import__("tempfile").mkdtemp(prefix="billing-e2e-"))
    database = tmp / "e2e.sqlite"
    object_id, service_id = seed(database)
    server = start_server(database)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=CHROMIUM, args=["--no-sandbox", "--disable-dev-shm-usage"]
            )
            context = browser.new_context(
                viewport={"width": 1280, "height": 900}, locale="ru-RU"
            )
            page = context.new_page()
            errors: list[str] = []
            page.on(
                "console",
                lambda message: errors.append(message.text) if message.type == "error" else None,
            )
            page.on("pageerror", lambda error: errors.append(str(error)))

            page.goto(f"{BASE}/login")
            page.fill('input[name="login"]', LOGIN)
            page.fill('input[name="password"]', PASSWORD)
            page.click('button[type="submit"]')
            page.wait_for_url(f"{BASE}/")
            check("вход под админом", page.url.rstrip("/") == BASE, page.url)

            page.click('a[aria-label="Следующий месяц"]')
            page.wait_for_load_state()
            check("сводка переключает месяц", "month=" in page.url, page.url)
            page.goto(f"{BASE}/")

            page.goto(f"{BASE}/object/{object_id}/2026/11")
            cons_before = page.inner_text(f"#cons-{service_id}")
            page.fill(f'input[name="cur-{service_id}"]', "123")
            page.wait_for_timeout(300)
            cons_after = page.inner_text(f"#cons-{service_id}").replace(" ", "")
            amount_after = page.inner_text(f"#amt-{service_id}").replace(" ", "")
            check(
                "расход меняется сразу по вводу, без сохранения",
                cons_before.replace(" ", "") != cons_after,
                f"{cons_before} → {cons_after}",
            )
            check("расход = 123 − 100 = 23", cons_after == "23", cons_after)
            check("сумма = 23 × 6,53 = 150,19", amount_after == "150,19", amount_after)
            debt_value = page.input_value(f'input[name="debt-{service_id}"]')
            check("пустое поле ввода не содержит «—»", debt_value == "", repr(debt_value))
            fits = page.evaluate(
                "() => { const box = document.querySelector('.table-scroll');"
                " return {scroll: box.scrollWidth, client: box.clientWidth}; }"
            )
            check(
                "таблица периода помещается по ширине (1280)",
                fits["scroll"] <= fits["client"] + 1,
                str(fits),
            )
            page.screenshot(path=str(ARTIFACTS / "period-desktop.png"), full_page=True)

            page.click('button[form="period-form"]')
            page.wait_for_selector(".ok", timeout=5000)
            check("период сохраняется", True)

            page.click('button[form="next-form"]')
            page.wait_for_url(f"**/object/{object_id}/2026/12")
            check("кнопка создаёт следующий период", page.url.endswith("/2026/12"), page.url)
            prev_value = page.input_value(f'input[name="prev-{service_id}"]').replace(" ", "")
            check("в новом периоде Пред = Тек (123)", prev_value == "123", prev_value)

            page.select_option(f'select[name="bank-{service_id}"]', "__custom__")
            check(
                "выбор «Свой…» показывает поле ввода",
                page.is_visible(f'input[name="bank_new-{service_id}"]'),
            )
            page.fill(f'input[name="bank_new-{service_id}"]', "Т-Банк")
            page.click('button[form="period-form"]')
            page.wait_for_selector(".ok", timeout=5000)
            page.reload()
            options = page.eval_on_selector_all(
                f'select[name="bank-{service_id}"] option', "els => els.map(e => e.value)"
            )
            check("свой банк сохранён в справочнике", "Т-Банк" in options, ", ".join(options))

            page.goto(f"{BASE}/")
            page.wait_for_timeout(1000)
            dialogs: list[str] = []
            page.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
            page.goto(f"{BASE}/payments")
            page.click('form[action$="/delete"] button')
            page.wait_for_timeout(500)
            check("удаление требует подтверждения", bool(dialogs), str(dialogs[:1]))
            registered = page.evaluate(
                "async () => { const r = await navigator.serviceWorker.getRegistration();"
                " return !!r; }"
            )
            check("service worker зарегистрирован", bool(registered))
            manifest = page.evaluate(
                "async () => { const r = await fetch('/manifest.webmanifest');"
                " const j = await r.json(); return {status: r.status, name: j.name,"
                " icons: j.icons.length, display: j.display}; }"
            )
            check(
                "манифест PWA отдаётся",
                manifest["status"] == 200 and manifest["name"] == "Коммуналка",
                str(manifest),
            )

            mobile = browser.new_context(
                viewport={"width": 390, "height": 844},
                is_mobile=True,
                device_scale_factor=2,
                locale="ru-RU",
            )
            mobile_page = mobile.new_page()
            mobile_page.goto(f"{BASE}/login")
            mobile_page.fill('input[name="login"]', LOGIN)
            mobile_page.fill('input[name="password"]', PASSWORD)
            mobile_page.click('button[type="submit"]')
            mobile_page.wait_for_url(f"{BASE}/")
            mobile_page.goto(f"{BASE}/object/{object_id}/2026/11")
            sizes = mobile_page.evaluate(
                "() => ({scroll: document.documentElement.scrollWidth,"
                " inner: window.innerWidth})"
            )
            check(
                "на телефоне нет горизонтальной прокрутки",
                sizes["scroll"] <= sizes["inner"] + 1,
                str(sizes),
            )
            bar = mobile_page.eval_on_selector(
                ".action-bar",
                "el => { const r = el.getBoundingClientRect();"
                " const s = getComputedStyle(el);"
                " return {position: s.position, bottom: Math.round(r.bottom),"
                " height: Math.round(r.height), inner: window.innerHeight}; }",
            )
            check(
                "панель действий закреплена снизу",
                bar["position"] == "fixed" and abs(bar["bottom"] - bar["inner"]) <= 2,
                str(bar),
            )
            check("панель действий не выше 140 px", bar["height"] <= 140, str(bar))
            mobile_page.screenshot(
                path=str(ARTIFACTS / "period-mobile.png"), full_page=True
            )
            mobile.close()

            check(
                "нет ошибок JavaScript",
                not [error for error in errors if "favicon" not in error],
                "; ".join(errors[:3]),
            )
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [name for name, ok, _ in results if not ok]
    print(f"\nИтог: {len(results) - len(failed)} из {len(results)} проверок пройдено")
    if failed:
        print("Провалено: " + ", ".join(failed))
        return 1
    print(f"Скриншоты: {ARTIFACTS}")
    return 0


def start_server(database: Path) -> subprocess.Popen:
    env = os.environ.copy()
    env.update(
        {
            "BILLING_DATABASE_URL": f"sqlite:///{database}",
            "BILLING_SECRET_KEY": "e2e-secret-" + "x" * 40,
            "BILLING_ENVIRONMENT": "dev",
            "BILLING_COOKIE_SECURE": "0",
        }
    )
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--log-level",
            "warning",
        ],
        cwd=str(ROOT),
        env=env,
    )
    for _ in range(100):
        try:
            with urllib.request.urlopen(f"{BASE}/healthz", timeout=1) as response:
                if response.status == 200:
                    return process
        except Exception:
            time.sleep(0.2)
    process.terminate()
    raise RuntimeError("сервер не поднялся")


if __name__ == "__main__":
    raise SystemExit(main())
