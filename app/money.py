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
    """Сумма для шаблонов: 1 234,56. Пусто → длинное тире."""
    if value is None:
        return "—"
    text = f"{money(value):,.2f}".replace(",", " ").replace(".", ",")
    return text
