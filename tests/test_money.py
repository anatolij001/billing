from decimal import Decimal

from app.money import amount, consumption, fmt, fmt_qty, fmt_rate, money, to_decimal, total


def test_consumption_from_readings():
    assert consumption(Decimal("100"), Decimal("114")) == Decimal("14")
    assert consumption(None, Decimal("114")) is None
    assert consumption(Decimal("100"), None) is None


def test_control_numbers_from_adr():
    """Приёмка 0012: свет 114 × 6,53 = 744,42; вода 10 × 55,32 = 553,20."""
    assert amount(Decimal("114"), Decimal("6.53")) == Decimal("744.42")
    assert amount(Decimal("10"), Decimal("55.32")) == Decimal("553.20")


def test_amount_with_debt_and_penalty():
    assert amount(Decimal("10"), Decimal("100"), Decimal("50"), Decimal("5")) == Decimal("1055.00")
    assert amount(Decimal("10"), Decimal("100"), Decimal("-50")) == Decimal("950.00")
    assert amount(None, Decimal("100")) is None


def test_rounding_half_up():
    assert amount(Decimal("1"), Decimal("0.005")) == Decimal("0.01")
    assert money(Decimal("2.345")) == Decimal("2.35")
    assert money(Decimal("-2.345")) == Decimal("-2.35")


def test_to_decimal_accepts_russian_input():
    assert to_decimal("1 234,56") == Decimal("1234.56")
    assert to_decimal(" 6.53 ") == Decimal("6.53")
    assert to_decimal("") is None
    assert to_decimal("нет") is None
    assert to_decimal(None) is None


def test_total_and_format():
    assert total([Decimal("1.10"), None, Decimal("2.20")]) == Decimal("3.30")
    assert fmt(Decimal("1234.5")) == "1 234,50"
    assert fmt(None) == "—"


def test_quantity_and_rate_format_like_ods():
    """Показания и расход — с разрядами, до 3 знаков; тариф — до 4."""
    assert fmt_qty(Decimal("114")) == "114"
    assert fmt_qty(Decimal("12345.678")) == "12 345,678"
    assert fmt_qty(Decimal("12.300")) == "12,3"
    assert fmt_qty(Decimal("12.3456")) == "12,346"
    assert fmt_qty(Decimal("0")) == "0"
    assert fmt_qty(Decimal("1234567")) == "1 234 567"
    assert fmt_qty(None) == "—"

    assert fmt_rate(Decimal("6.53")) == "6,53"
    assert fmt_rate(Decimal("6.534567")) == "6,5346"
    assert fmt_rate(Decimal("7")) == "7"
    assert fmt_rate(Decimal("1234.5")) == "1 234,5"
