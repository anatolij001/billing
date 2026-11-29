"""Сверка с реальными .ods. Тест скипается, если файлов нет."""

import os
from decimal import Decimal
from pathlib import Path

import pytest
from sqlmodel import select

import app.db as db
from app.models import Accrual, BillingObject, Service, Tax
from scripts.import_ods import run_import

ODS = Path(
    os.environ.get("BILLING_ODS_FILE", "~/Nextcloud/Сидоров АН/Коммуналка/Начисления.ods")
).expanduser()

pytestmark = [
    pytest.mark.control,
    pytest.mark.skipif(not ODS.exists(), reason="нет рабочего .ods"),
]


@pytest.fixture(autouse=True)
def engine_patch(engine):
    db._engine = engine
    yield
    db._engine = None


def accrual_of(session, code: str, service_code: str, year: int, month: int) -> Accrual:
    obj = session.exec(select(BillingObject).where(BillingObject.code == code)).one()
    service = session.exec(
        select(Service).where(Service.object_id == obj.id, Service.code == service_code)
    ).one()
    return session.exec(
        select(Accrual).where(
            Accrual.object_id == obj.id,
            Accrual.service_id == service.id,
            Accrual.year == year,
            Accrual.month == month,
        )
    ).one()


def test_control_month_matches_table(session):
    """Приёмка 0012: Кутепов АИ, январь 2025 — 114×6,53 и 10×55,32."""
    run_import(ODS, (2025, 1), (2025, 1), None, apply=True)
    light = accrual_of(session, "kut", "svet", 2025, 1)
    assert light.consumption == Decimal("114")
    assert light.rate == Decimal("6.53")
    assert light.amount == Decimal("744.42")

    water = accrual_of(session, "kut", "voda", 2025, 1)
    assert water.consumption == Decimal("10")
    assert water.rate == Decimal("55.32")
    assert water.amount == Decimal("553.20")


def test_november_and_december_imported(session):
    """Перенос с ноября 2026: ноябрь и декабрь есть, более ранних периодов нет."""
    report = run_import(ODS, (2026, 11), None, None, apply=True)
    rows = session.exec(select(Accrual)).all()
    assert rows
    assert all((row.year, row.month) >= (2026, 11) for row in rows)
    assert any((row.year, row.month) == (2026, 11) for row in rows)
    assert any((row.year, row.month) == (2026, 12) for row in rows)

    objects = session.exec(select(BillingObject)).all()
    assert {obj.code for obj in objects} >= {"dem", "kut", "sid", "sid-krd", "spb"}
    assert report.taxes > 0
    assert session.exec(select(Tax)).all()
