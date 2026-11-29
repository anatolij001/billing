import re
from datetime import date
from decimal import Decimal

from sqlmodel import select

from app.models import Accrual, AuditLog, Bank, Payment, Tax
from tests.conftest import login


def test_anonymous_redirects_to_login(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "Вход" in response.text


def test_login_rejects_wrong_password(client, admin):
    response = client.post("/login", data={"login": admin.login, "password": "wrong"})
    assert response.status_code == 401
    assert "Неверный логин или пароль" in response.text


def test_login_accepts_valid_password(client, admin):
    response = login(client, admin.login, "test-password-123")
    assert response.status_code == 200
    assert admin.login in response.text


def test_dashboard_shows_totals(admin_client, objects, accrual):
    response = admin_client.get("/")
    assert response.status_code == 200
    assert "Объект А" in response.text
    assert "744,42" in response.text


def test_owner_sees_only_own_object(owner_client, objects, accrual):
    first, second, _ = objects
    own = owner_client.get(f"/object/{second.id}/2025/1")
    assert own.status_code == 200
    assert "Объект Б" in own.text

    foreign = owner_client.get(f"/object/{first.id}/2025/1")
    assert foreign.status_code == 404


def test_owner_cannot_register_payment(owner_client, objects, session):
    first, _, _ = objects
    response = owner_client.post(
        "/payments",
        data={"object_id": first.id, "year": 2025, "month": "1", "amount": "100"},
        follow_redirects=False,
    )
    assert response.status_code == 403
    assert session.exec(select(Payment)).all() == []


def test_admin_registers_payment_and_audit(admin_client, objects, session):
    first, _, _ = objects
    response = admin_client.post(
        "/payments",
        data={
            "object_id": first.id,
            "year": 2025,
            "month": "1",
            "paid_on": "2025-02-10",
            "amount": "744,42",
            "method": "ВТБ",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    payment = session.exec(select(Payment)).one()
    assert payment.amount == Decimal("744.42")
    assert payment.paid_on == date(2025, 2, 10)
    actions = {entry.action for entry in session.exec(select(AuditLog)).all()}
    assert "payment" in actions


def test_save_period_computes_amount(admin_client, objects, session):
    first, _, services = objects
    service = services[0]
    response = admin_client.post(
        f"/object/{first.id}/2025/3",
        data={
            f"prev-{service.id}": "0",
            f"cur-{service.id}": "114",
            f"rate-{service.id}": "6,53",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    row = session.exec(
        select(Accrual).where(Accrual.year == 2025, Accrual.month == 3)
    ).one()
    assert row.consumption == Decimal("114")
    assert row.amount == Decimal("744.42")
    assert row.source == "manual"
    assert any(entry.action == "save_period" for entry in session.exec(select(AuditLog)).all())


def test_manual_amount_override(admin_client, objects, session):
    first, _, services = objects
    service = services[0]
    admin_client.post(
        f"/object/{first.id}/2025/4",
        data={
            f"prev-{service.id}": "0",
            f"cur-{service.id}": "10",
            f"rate-{service.id}": "100",
            f"override-{service.id}": "on",
            f"amount-{service.id}": "999,99",
        },
        follow_redirects=False,
    )
    row = session.exec(
        select(Accrual).where(Accrual.year == 2025, Accrual.month == 4)
    ).one()
    assert row.amount == Decimal("999.99")


def test_period_table_columns_align(admin_client, objects, accrual):
    """Регрессия: число ячеек в строке услуги совпадает с числом колонок в шапке."""
    first, _, _ = objects
    page = admin_client.get(f"/object/{first.id}/2025/1").text

    row = re.search(r'<tr id="row-\d+"[^>]*>(.*?)</tr>', page, re.S)
    assert row is not None
    cells = len(re.findall(r"<td[ >]", row.group(1)))
    assert cells == 13

    head = re.search(r"<thead>(.*?)</thead>", page, re.S).group(1)
    second_row = re.findall(r"<tr>(.*?)</tr>", head, re.S)[-1]
    header_cells = len(re.findall(r"<th[ >]", second_row)) + 1  # + «Услуга» с rowspan
    assert header_cells == cells


def test_save_period_marks(admin_client, objects, session):
    first, _, services = objects
    service = services[0]
    admin_client.post(
        f"/object/{first.id}/2025/6",
        data={
            f"prev-{service.id}": "0",
            f"cur-{service.id}": "5",
            f"rate-{service.id}": "10",
            f"readings_on-{service.id}": "2025-06-20",
            f"paid-{service.id}": "50",
            f"paid_on-{service.id}": "2025-06-25",
            f"bank-{service.id}": "ВТБ",
            f"receipt-{service.id}": "on",
        },
        follow_redirects=False,
    )
    row = session.exec(
        select(Accrual).where(Accrual.year == 2025, Accrual.month == 6)
    ).one()
    assert row.readings_on == date(2025, 6, 20)
    assert row.paid == Decimal("50.00")
    assert row.paid_on == date(2025, 6, 25)
    assert row.bank == "ВТБ"
    assert row.receipt is True


def test_banks_admin(admin_client, session):
    response = admin_client.post(
        "/admin/banks", data={"name": "Тест-Банк"}, follow_redirects=False
    )
    assert response.status_code == 303
    assert session.exec(select(Bank).where(Bank.name == "Тест-Банк")).first() is not None

    page = admin_client.get("/admin/banks")
    assert page.status_code == 200
    assert "Тест-Банк" in page.text


def test_owner_cannot_manage_banks(owner_client):
    assert owner_client.get("/admin/banks").status_code == 403


def test_create_next_period_copies_readings(admin_client, objects, accrual, session):
    first, _, services = objects
    response = admin_client.post(
        f"/object/{first.id}/2025/1/next", follow_redirects=False
    )
    assert response.status_code == 303
    assert response.headers["location"] == f"/object/{first.id}/2025/2"

    rows = session.exec(
        select(Accrual).where(Accrual.year == 2025, Accrual.month == 2)
    ).all()
    assert len(rows) == 2  # по строке на каждую услугу
    assert all(row.source == "carry" for row in rows)
    light = session.exec(
        select(Accrual).where(
            Accrual.month == 2, Accrual.service_id == services[0].id
        )
    ).one()
    assert light.prev == Decimal("114.000")

    # повторный клик не создаёт дублей
    admin_client.post(f"/object/{first.id}/2025/1/next", follow_redirects=False)
    assert len(session.exec(select(Accrual).where(Accrual.month == 2)).all()) == 2


def test_save_period_fills_prev_from_previous(admin_client, objects, accrual, session):
    first, _, services = objects
    service = services[0]
    admin_client.post(
        f"/object/{first.id}/2025/2",
        data={f"cur-{service.id}": "120", f"rate-{service.id}": "6,53"},
        follow_redirects=False,
    )
    row = session.exec(
        select(Accrual).where(
            Accrual.service_id == service.id, Accrual.year == 2025, Accrual.month == 2
        )
    ).one()
    assert row.prev == Decimal("114.000")
    assert row.consumption == Decimal("6.000")


def test_custom_bank_created_and_reused(admin_client, objects, session):
    first, _, services = objects
    service = services[0]
    admin_client.post(
        f"/object/{first.id}/2025/3",
        data={
            f"cur-{service.id}": "10",
            f"rate-{service.id}": "10",
            f"bank-{service.id}": "__custom__",
            f"bank_new-{service.id}": "Тест-Банк",
        },
        follow_redirects=False,
    )
    row = session.exec(select(Accrual).where(Accrual.month == 3)).one()
    assert row.bank == "Тест-Банк"

    bank = session.exec(select(Bank).where(Bank.name == "Тест-Банк")).one()
    assert bank.is_active is True
    page = admin_client.get(f"/object/{first.id}/2025/3").text
    assert "Тест-Банк" in page


def test_readings_check_page(admin_client, objects, accrual, session):
    first, _, services = objects
    service = services[0]
    session.add(
        Accrual(
            object_id=first.id,
            service_id=service.id,
            year=2025,
            month=2,
            prev=Decimal("100"),
            cur=Decimal("110"),
        )
    )
    session.commit()

    page = admin_client.get("/checks/readings")
    assert page.status_code == 200
    assert "СВЕТ" in page.text
    assert "Всего расхождений: 1" in page.text


def test_readings_check_forbidden_for_owner(owner_client):
    assert owner_client.get("/checks/readings").status_code == 403


def test_dashboard_month_navigation_and_debt(admin_client, objects, accrual, session):
    import html as html_lib

    from app.models import Payment

    first, _, _ = objects
    session.add(
        Payment(
            object_id=first.id,
            year=2025,
            month=1,
            paid_on=date(2025, 2, 10),
            amount=Decimal("500.00"),
            method="ВТБ",
        )
    )
    session.commit()

    page = admin_client.get("/?year=2025&month=1")
    assert page.status_code == 200
    text = html_lib.unescape(page.text)
    assert "оплачено 500,00" in text
    assert "долг 244,42" in text
    assert "/?year=2024&month=12" in text
    assert "/?year=2025&month=2" in text


def test_taxes_totals_and_edit(admin_client, session):
    from app.models import Tax

    admin_client.post(
        "/taxes",
        data={
            "year": "2026",
            "payer": "Тест",
            "object_title": "Объект",
            "accrued": "1000",
            "paid": "400",
        },
        follow_redirects=False,
    )
    page = admin_client.get("/taxes")
    assert "ИТОГО за 2026" in page.text
    assert "остаток 600,00" in page.text

    tax = session.exec(select(Tax)).one()
    admin_client.post(
        f"/taxes/{tax.id}",
        data={
            "year": "2026",
            "payer": "Тест",
            "object_title": "Объект",
            "accrued": "1000",
            "paid": "900",
        },
        follow_redirects=False,
    )
    session.expire_all()
    assert session.get(Tax, tax.id).paid == Decimal("900.00")

    edit_page = admin_client.get(f"/taxes?edit={tax.id}")
    assert 'value="900,00"' in edit_page.text
    assert "Изменить запись" in edit_page.text


def test_payments_filter_and_remaining(admin_client, objects, accrual, session):
    from app.models import Payment

    first, _, _ = objects
    session.add(
        Payment(
            object_id=first.id,
            year=2025,
            month=1,
            paid_on=date(2025, 2, 10),
            amount=Decimal("500.00"),
            method="ВТБ",
        )
    )
    session.commit()

    page = admin_client.get(f"/payments?object_id={first.id}&year=2025&month=1")
    assert page.status_code == 200
    assert "осталось 244,42" in page.text
    assert "500,00" in page.text


def test_payment_rejects_bad_month(admin_client, objects):
    first, _, _ = objects
    response = admin_client.post(
        "/payments",
        data={"object_id": first.id, "year": 2025, "month": "13", "amount": "10"},
        follow_redirects=False,
    )
    assert response.status_code == 400


def test_journal_filters_and_pagination(admin_client, session):
    from app.models import AuditLog

    for index in range(60):
        session.add(
            AuditLog(login="u1", action="save_period", entity="accrual", entity_id=str(index))
        )
    session.add(AuditLog(login="u2", action="zero_special", entity="user"))
    session.commit()

    page = admin_client.get("/journal?action=zero_special")
    assert "Записей: 1" in page.text

    first_page = admin_client.get("/journal")
    assert "страница 1 из 2" in first_page.text
    second_page = admin_client.get("/journal?page=2")
    assert "страница 2 из 2" in second_page.text


def test_period_summary_and_fill_prev(admin_client, objects, accrual):
    first, _, _ = objects
    page = admin_client.get(f"/object/{first.id}/2025/1").text
    assert "Начислено" in page and "долг" in page
    assert "data-expected=" in page
    assert 'id="fill-prev"' in page


def test_print_marks_columns_and_no_duplicate_address(admin_client, objects, accrual, session):
    first, _, _ = objects
    first.address = "ул. Тестовая 1"  # уже есть в payer_line
    session.add(first)
    session.commit()

    page = admin_client.get("/print/2025/1").text
    for column in ("Оплачено", "Банк", "Квитанция"):
        assert column in page
    assert page.count("ул. Тестовая 1") == 1


def test_period_page_formats_numbers_like_ods(admin_client, objects, accrual):
    first, _, _ = objects
    page = admin_client.get(f"/object/{first.id}/2025/1").text
    assert "744,42" in page
    assert "6,53" in page
    assert "744.42" not in page


def test_print_form_contains_required_lines(admin_client, objects, accrual, session):
    first, _, _ = objects
    session.add(
        Payment(
            object_id=first.id,
            year=2025,
            month=1,
            paid_on=date(2025, 2, 10),
            amount=Decimal("744.42"),
            method="ВТБ",
        )
    )
    session.commit()

    response = admin_client.get("/print/2025/1")
    assert response.status_code == 200
    text = response.text
    assert "Коммуналка за январь 2025 г." in text
    assert "Тестов Т.Т., ул. Тестовая 1" in text
    assert "Оплачено 10.02.2025 через ВТБ" in text
    assert "СВЕТ" in text
    assert "ИТОГО" in text
    assert "744,42" in text


def test_print_object_forbidden_for_foreign_object(owner_client, objects, accrual):
    first, _, _ = objects
    assert owner_client.get(f"/print/object/{first.id}/2025/1").status_code == 404


def test_csv_export(admin_client, objects, accrual):
    response = admin_client.get("/export/2025/1.csv")
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "Объект А" in response.text
    assert "744,42" in response.text


def test_taxes_create_and_list(admin_client, session):
    response = admin_client.post(
        "/taxes",
        data={
            "year": "2024",
            "payer": "Тестовый Плательщик",
            "object_title": "Земля — Тест",
            "accrued": "1000",
            "paid": "500",
            "paid_on": "2025-10-06",
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    tax = session.exec(select(Tax)).one()
    assert tax.accrued == Decimal("1000.00")
    page = admin_client.get("/taxes")
    assert "2024" in page.text
    assert "Тестовый Плательщик" in page.text


def test_owner_cannot_create_tax(owner_client, session):
    response = owner_client.post("/taxes", data={"year": "2024"}, follow_redirects=False)
    assert response.status_code == 403
    assert session.exec(select(Tax)).all() == []


def test_pwa_endpoints(client):
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    assert manifest.json()["name"] == "Коммуналка"
    assert manifest.json()["icons"][0]["sizes"] == "192x192"

    worker = client.get("/sw.js")
    assert worker.status_code == 200
    assert "javascript" in worker.headers["content-type"]


def test_healthz(client):
    response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_static_has_cache_header(client):
    response = client.get("/static/app.css")
    assert response.status_code == 200
    assert "max-age=600" in response.headers.get("cache-control", "")
    assert response.headers.get("x-content-type-options") == "nosniff"


def test_login_rate_limited_after_failures(client, session):
    from sqlmodel import select

    from app.models import AuditLog

    for _ in range(5):
        response = client.post(
            "/login", data={"login": "brute", "password": "wrong-password"}
        )
        assert response.status_code == 401

    blocked = client.post("/login", data={"login": "brute", "password": "wrong-password"})
    assert blocked.status_code == 429
    assert "Слишком много попыток" in blocked.text

    actions = {entry.action for entry in session.exec(select(AuditLog)).all()}
    assert "login_failed" in actions
    assert "login_blocked" in actions


def test_cross_origin_post_blocked(client, admin):
    response = client.post(
        "/login",
        data={"login": admin.login, "password": "test-password-123"},
        headers={"Origin": "https://evil.example"},
        follow_redirects=False,
    )
    assert response.status_code == 403
