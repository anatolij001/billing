"""Расчёт начислений. Все деньги — Decimal, округление до копейки (half-up)."""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def to_decimal(value: object) -> Decimal | None:
    """Приводит значение из формы/файла к Decimal. Пустое → None."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, str):
        text = value.strip().replace(" ", "").replace(",", ".")
        if not text:
            return None
        try:
            return Decimal(text)
        except InvalidOperation:
            return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    return None


def money(value: Decimal | None) -> Decimal | None:
    if value is None:
        return None
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def consumption(prev: Decimal | None, cur: Decimal | None) -> Decimal | None:
    """Расход = Тек − Пред. Неполные показания → None."""
    if prev is None or cur is None:
        return None
    return cur - prev


def amount(
    consumption_value: Decimal | None,
    rate: Decimal | None,
    debt: Decimal | None = None,
    penalty: Decimal | None = None,
) -> Decimal | None:
    """Сумма = Расход × Тариф + Долг/переплата + Пеня."""
    if consumption_value is None or rate is None:
        return None
    total = consumption_value * rate + (debt or ZERO) + (penalty or ZERO)
    return money(total)


def total(values: Iterable[Decimal | None]) -> Decimal:
    return money(sum((v for v in values if v is not None), ZERO)) or ZERO


def fmt(value: Decimal | None) -> str:
    """Деньги для шаблонов: 1 234,56. Пусто → длинное тире."""
    if value is None:
        return "—"
    text = f"{money(value):,.2f}".replace(",", " ").replace(".", ",")
    return text


QTY_PLACES = Decimal("0.001")
RATE_PLACES = Decimal("0.0001")


def round_qty(value: Decimal | None) -> Decimal | None:
    """Показания и расход: до 3 знаков (в исходной таблице — целые или до 3)."""
    if value is None:
        return None
    return value.quantize(QTY_PLACES, rounding=ROUND_HALF_UP)


def round_rate(value: Decimal | None) -> Decimal | None:
    """Тариф: до 4 знаков."""
    if value is None:
        return None
    return value.quantize(RATE_PLACES, rounding=ROUND_HALF_UP)


def _trim_zeros(text: str) -> str:
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in {"-0", ""} else text


def _grouped(value: Decimal, places: int, keep_zeros: bool) -> str:
    text = f"{value:,.{places}f}".replace(",", " ")
    if not keep_zeros:
        text = _trim_zeros(text)
    return text.replace(".", ",")


def fmt_qty(value: Decimal | None) -> str:
    """Количество: разряды через пробел, до 3 знаков без лишних нулей (12 345 / 12,345)."""
    rounded = round_qty(value)
    if rounded is None:
        return "—"
    return _grouped(rounded, 3, keep_zeros=False)


def fmt_rate(value: Decimal | None) -> str:
    """Тариф: разряды через пробел, до 4 знаков (6,53 / 1 234,5678)."""
    rounded = round_rate(value)
    if rounded is None:
        return "—"
    return _grouped(rounded, 4, keep_zeros=False)
