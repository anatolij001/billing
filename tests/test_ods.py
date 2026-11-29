from decimal import Decimal
from pathlib import Path

from scripts.ods import header_map, iter_month_blocks, month_of, read_workbook, year_of
from tests.ods_builder import Repeat, build_ods, sample_accruals_workbook


def test_month_and_year_parsing():
    assert month_of("ЯНВАРЬ 2025") == 1
    assert month_of("30 апреля 2026 — замена водомеров") == 4
    assert month_of("МАЙ2026") == 5
    assert month_of("МЕСЯЦ\nГОД") is None
    assert year_of("ДЕКАБРЬ 2026") == 2026


def test_header_map_uses_labels_not_letters():
    path = build_ods(
        Path("/tmp/billing-test-header.ods"),
        {
            "Лист": [
                ["ЯНВАРЬ 2025", "Пред", "Тек", "Расход", "Тариф", "Пени", "Сумма к оплате"],
                ["СВЕТ", 1, 2, 1, Decimal("6.5"), Decimal("1.0"), Decimal("7.5")],
                ["ИТОГО", None, None, None, None, None, Decimal("7.5")],
            ]
        },
    )
    sheet = read_workbook(path)[0]
    block = iter_month_blocks(sheet)[0]
    assert block.year == 2025 and block.month == 1
    assert block.services[0].values["penalty"] == Decimal("1.0")
    assert block.services[0].values["amount"] == Decimal("7.5")
    assert block.total["amount"] == Decimal("7.5")


def test_repeated_columns_do_not_shift_fields():
    path = build_ods(
        Path("/tmp/billing-test-repeat.ods"),
        {
            "Лист": [
                ["ФЕВРАЛЬ 2025", "Пред", "Тек", "Расход", "Тариф", "Сумма", Repeat(None, 3)],
                ["СВЕТ", 0, 5, 5, Decimal("2.00"), Decimal("10.00"), Repeat(None, 3)],
                ["ИТОГО", None, None, None, None, Decimal("10.00"), Repeat(None, 3)],
            ]
        },
    )
    sheet = read_workbook(path)[0]
    mapping = header_map(sheet.rows[0])
    assert mapping["prev"] == 1
    assert mapping["amount"] == 5
    assert sheet.rows[1].cell(mapping["amount"]).number == Decimal("10.00")


def test_sample_workbook_structure():
    path = sample_accruals_workbook(Path("/tmp/billing-test-sample.ods"))
    sheets = {sheet.name: sheet for sheet in read_workbook(path)}
    assert set(sheets) == {"Кутепов АИ", "Налоги"}
    blocks = iter_month_blocks(sheets["Кутепов АИ"])
    assert [(b.year, b.month) for b in blocks] == [(2025, 1), (2025, 2)]
    january = blocks[0]
    assert [line.title for line in january.services] == ["СВЕТ", "ВОДА"]
    assert january.services[0].values["amount"] == Decimal("744.42")
    assert january.services[1].values["consumption"] == Decimal("10")
