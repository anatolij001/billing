from decimal import Decimal

import pytest
from sqlmodel import select

import app.db as db
from app.models import Accrual, BillingObject, Service, Tax
from scripts.import_ods import run_import
from tests.ods_builder import sample_accruals_workbook


@pytest.fixture
def workbook(tmp_path):
    return sample_accruals_workbook(tmp_path / "accruals.ods")


@pytest.fixture(autouse=True)
def engine_patch(engine):
    db._engine = engine
    yield
    db._engine = None


def test_import_writes_accruals(session, workbook):
    report = run_import(workbook, (2025, 1), None, None, apply=True)
    assert report.mode == "apply"
    assert report.sheets["Кутепов АИ"]["blocks"] == 2

    obj = session.exec(select(BillingObject).where(BillingObject.code == "kut")).one()
    assert obj.title == "Кутепов АИ"
    services = session.exec(select(Service).where(Service.object_id == obj.id)).all()
    assert {service.code for service in services} == {"svet", "voda"}

    rows = session.exec(select(Accrual).where(Accrual.year == 2025, Accrual.month == 1)).all()
    assert len(rows) == 2
    by_amount = {row.amount: row for row in rows}
    assert Decimal("744.42") in by_amount
    assert Decimal("553.20") in by_amount
    light = by_amount[Decimal("744.42")]
    assert light.consumption == Decimal("114")
    assert light.rate == Decimal("6.53")


def test_import_respects_since(session, workbook):
    run_import(workbook, (2025, 2), None, None, apply=True)
    rows = session.exec(select(Accrual)).all()
    assert len(rows) == 1
    assert (rows[0].year, rows[0].month) == (2025, 2)


def test_dry_run_writes_nothing(session, workbook):
    run_import(workbook, (2025, 1), None, None, apply=False)
    assert session.exec(select(Accrual)).all() == []
    assert session.exec(select(BillingObject)).all() == []


def test_import_taxes_skips_total_rows(session, workbook):
    run_import(workbook, (2025, 1), None, None, apply=True)
    taxes = session.exec(select(Tax)).all()
    assert len(taxes) == 1
    assert taxes[0].year == 2024
    assert taxes[0].payer == "Тестовый Плательщик"
    assert taxes[0].accrued == Decimal("1000.00")


def test_reimport_updates_instead_of_duplicating(session, workbook):
    run_import(workbook, (2025, 1), None, None, apply=True)
    run_import(workbook, (2025, 1), None, None, apply=True)
    rows = session.exec(select(Accrual)).all()
    assert len(rows) == 3  # 2 строки января + 1 строка февраля, без дублей


def test_payer_line_imported_from_print_form(session, workbook, tmp_path):
    from tests.ods_builder import build_ods

    print_file = build_ods(
        tmp_path / "print.ods",
        {
            "Кутепов АИ": [
                [
                    "Коммуналка за январь 2025 г.\n"
                    "Тестов Т.Т., ул. Тестовая 1\n"
                    "Оплачено 10.02.2025 через ВТБ"
                ],
                ["ЯНВАРЬ", "Пред", "Тек", "Расход", "Тариф", "Сумма"],
            ]
        },
    )
    run_import(workbook, (2025, 1), None, print_file, apply=True)
    obj = session.exec(select(BillingObject).where(BillingObject.code == "kut")).one()
    assert obj.payer_line == "Тестов Т.Т., ул. Тестовая 1"
