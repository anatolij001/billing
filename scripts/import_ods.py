"""Импорт начислений и налогов из .ods в базу.

Суммы берутся из файла как есть (в файле встречаются разные формулы),
расчёт используется только для проверки и предупреждений.
"""

from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlmodel import Session, select

from app.db import get_engine
from app.money import amount as calc_amount
from app.money import consumption as calc_consumption
from app.money import money as round_money
from app.money import round_qty, round_rate
from scripts.ods import MonthBlock, Sheet, date_from_text, iter_month_blocks, read_workbook

SHEET_OBJECTS: dict[str, tuple[str, str, int]] = {
    "Дементова ВИ": ("dem", "Дементова ВИ", 10),
    "Кутепов АИ": ("kut", "Кутепов АИ", 20),
    "Сидоров АН": ("sid", "Сидоров АН", 30),
    "Сидоров АН Краснодар": ("sid-krd", "Сидоров АН Краснодар", 40),
    "Питер - аренда": ("spb", "Питер - аренда", 50),
}
PRINT_SHEETS = {"Сидоров": "sid", "Кутепов АИ": "kut"}
TAX_SHEET = "Налоги"

TRANSLIT = {
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
    "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
    "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "c",
    "ч": "ch", "ш": "sh", "щ": "sch", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
    "я": "ya",
}


def slugify(text: str, limit: int = 40) -> str:
    lowered = text.strip().lower().replace("ё", "е")
    transliterated = "".join(TRANSLIT.get(char, char) for char in lowered)
    slug = re.sub(r"[^a-z0-9]+", "-", transliterated).strip("-")
    return slug[:limit] or "service"


@dataclass
class ImportReport:
    mode: str = "dry-run"
    since: str = ""
    sheets: dict[str, dict] = field(default_factory=dict)
    duplicates: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    taxes: int = 0
    payer_lines: int = 0

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)


def month_key(year: int, month: int) -> tuple[int, int]:
    return year, month


def parse_period(text: str) -> tuple[int, int]:
    year_text, month_text = text.split("-", 1)
    return int(year_text), int(month_text)


def pick_blocks(blocks: list[MonthBlock], report: ImportReport) -> list[MonthBlock]:
    """Один блок на период: при дубле берём наиболее заполненный."""
    grouped: dict[tuple[int, int], list[MonthBlock]] = collections.defaultdict(list)
    for block in blocks:
        grouped[month_key(block.year, block.month)].append(block)
    chosen: list[MonthBlock] = []
    for key in sorted(grouped):
        variants = grouped[key]
        if len(variants) > 1:
            report.duplicates.append(f"{key[0]}-{key[1]:02d}: блоков {len(variants)}")
            variants = sorted(variants, key=lambda b: b.filled_numbers, reverse=True)
        chosen.append(variants[0])
    return chosen


def amount_matches(values: dict[str, object]) -> bool:
    """Сходится ли сумма с файла хотя бы с одним вариантом формулы."""
    consumption = values.get("consumption")
    rate = values.get("rate")
    stored = values.get("amount")
    if not isinstance(consumption, Decimal) or not isinstance(rate, Decimal):
        return True
    if not isinstance(stored, Decimal):
        return True
    debt = values.get("debt") if isinstance(values.get("debt"), Decimal) else None
    penalty = values.get("penalty") if isinstance(values.get("penalty"), Decimal) else None
    plain = calc_amount(consumption, rate, None, None)
    with_extra = calc_amount(consumption, rate, debt, penalty)
    stored_rounded = stored.quantize(Decimal("0.01"))
    return stored_rounded in {plain, with_extra}


def get_object(session: Session, code: str, title: str, sort_order: int):
    from app.models import BillingObject

    obj = session.exec(select(BillingObject).where(BillingObject.code == code)).first()
    if obj is None:
        obj = BillingObject(code=code, title=title, sort_order=sort_order)
        session.add(obj)
        session.flush()
    return obj


def next_sort_order(session: Session, object_id: int) -> int:
    from app.models import Service

    existing = session.exec(select(Service).where(Service.object_id == object_id)).all()
    return max((service.sort_order for service in existing), default=0) + 10


def get_service(session: Session, object_id: int, title: str):
    from app.models import Service

    code = slugify(title)
    existing = session.exec(
        select(Service).where(Service.object_id == object_id, Service.code == code)
    ).first()
    if existing is not None:
        return existing
    suffix = 2
    while session.exec(
        select(Service).where(Service.object_id == object_id, Service.code == f"{code}-{suffix}")
    ).first():
        suffix += 1
    service = Service(
        object_id=object_id,
        code=code if suffix == 2 else f"{code}-{suffix}",
        title=title[:200],
        sort_order=next_sort_order(session, object_id),
    )
    session.add(service)
    session.flush()
    return service


def _as_date(value: object, block: MonthBlock) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        return date_from_text(value, block.year, block.month)
    return None


def _as_bool(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float | Decimal):
        return bool(value)
    text = str(value).strip().lower()
    return text not in {"", "нет", "0", "-", "no", "false"}


def _match_bank(names: list[str], value: object) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    for name in names:
        if name.lower() in text:
            return name
    return ""


def import_sheet(
    session: Session,
    sheet: Sheet,
    since: tuple[int, int],
    until: tuple[int, int] | None,
    report: ImportReport,
) -> None:
    from app.models import Accrual, Bank, Meter

    code, title, order = SHEET_OBJECTS[sheet.name]
    obj = get_object(session, code, title, order)
    bank_names = [
        bank.name
        for bank in session.exec(
            select(Bank).where(Bank.is_active.is_(True)).order_by(Bank.sort_order)
        )
    ]
    blocks = pick_blocks(iter_month_blocks(sheet), report)
    stats = {"blocks": 0, "rows": 0, "skipped": 0, "mismatches": 0, "no_amount": 0}
    for block in blocks:
        key = month_key(block.year, block.month)
        if key < since or (until is not None and key > until):
            stats["skipped"] += 1
            continue
        stats["blocks"] += 1
        for line in block.services:
            service = get_service(session, obj.id, line.title)
            if line.account:
                meter = session.exec(select(Meter).where(Meter.service_id == service.id)).first()
                if meter is None:
                    session.add(Meter(service_id=service.id, account_no=line.account))
                elif meter.account_no != line.account:
                    meter.account_no = line.account
                    session.add(meter)

            values = dict(line.values)
            prev = values.get("prev") if isinstance(values.get("prev"), Decimal) else None
            cur = values.get("cur") if isinstance(values.get("cur"), Decimal) else None
            consumption = (
                values.get("consumption")
                if isinstance(values.get("consumption"), Decimal)
                else calc_consumption(prev, cur)
            )
            prev = round_qty(prev)
            cur = round_qty(cur)
            consumption = round_qty(consumption)
            fields = ("rate", "debt", "prior_due", "penalty", "amount", "paid", "rest")
            numbers = {
                key_name: (
                    round_rate(values.get(key_name))
                    if key_name == "rate" and isinstance(values.get(key_name), Decimal)
                    else round_money(values.get(key_name))
                    if isinstance(values.get(key_name), Decimal)
                    else None
                )
                for key_name in fields
            }
            stored_amount = numbers["amount"]
            if stored_amount is None:
                stored_amount = calc_amount(
                    consumption, numbers["rate"], numbers["debt"], numbers["penalty"]
                )
                if stored_amount is not None:
                    stats["no_amount"] += 1
            if not amount_matches({**values, "consumption": consumption, "amount": stored_amount}):
                stats["mismatches"] += 1

            accrual = session.exec(
                select(Accrual).where(
                    Accrual.object_id == obj.id,
                    Accrual.service_id == service.id,
                    Accrual.year == block.year,
                    Accrual.month == block.month,
                )
            ).first()
            if accrual is None:
                accrual = Accrual(
                    object_id=obj.id,
                    service_id=service.id,
                    year=block.year,
                    month=block.month,
                    source="import",
                )
            accrual.prev = prev
            accrual.cur = cur
            accrual.consumption = consumption
            for key_name, value in numbers.items():
                setattr(accrual, key_name, value)
            accrual.amount = stored_amount
            accrual.reported_by = str(values.get("reported_by") or "")[:200]
            accrual.payment_method = str(values.get("payment_method") or "")[:100]
            accrual.readings_on = _as_date(values.get("readings_on"), block) or _as_date(
                accrual.reported_by, block
            )
            accrual.paid_on = _as_date(values.get("paid_on"), block) or _as_date(
                values.get("paid"), block
            )
            accrual.bank = _match_bank(bank_names, values.get("payment_method"))
            accrual.receipt = _as_bool(values.get("receipt"))
            session.add(accrual)
            stats["rows"] += 1
    report.sheets[sheet.name] = stats
    session.flush()


def import_taxes(session: Session, sheet: Sheet, report: ImportReport) -> None:
    """Лист «Налоги»: Год | Плательщик | Объект | Начислено | Оплата | Дата."""
    from app.models import Tax

    count = 0
    for row in sheet.rows:
        year_cell = row.cell(0)
        if year_cell.number is None:
            continue
        year = int(year_cell.number)
        payer = " ".join(row.cell(1).text.split())
        object_title = " ".join(row.cell(2).text.split())
        if not payer and not object_title:
            continue
        accrued = row.cell(3).number
        paid = row.cell(4).number
        paid_on = row.cell(5).date
        existing = session.exec(
            select(Tax).where(
                Tax.year == year,
                Tax.payer == payer,
                Tax.object_title == object_title,
            )
        ).first()
        if existing is None:
            existing = Tax(year=year, payer=payer, object_title=object_title)
        existing.accrued = accrued
        existing.paid = paid
        existing.paid_on = paid_on
        session.add(existing)
        count += 1
    report.taxes = count
    session.flush()


def import_payer_lines(session: Session, workbook_path: Path, report: ImportReport) -> None:
    """ФИО и адрес для печати — из второй строки шапки печатной формы."""
    from app.models import BillingObject

    for sheet in read_workbook(workbook_path):
        code = PRINT_SHEETS.get(sheet.name)
        if code is None or not sheet.rows:
            continue
        lines = [part.strip() for part in sheet.rows[0].cell(0).text.split("\n") if part.strip()]
        if len(lines) < 2:
            continue
        payer_line = lines[1][:300]
        obj = session.exec(select(BillingObject).where(BillingObject.code == code)).first()
        if obj is None:
            report.warnings.append(f"объект {code} не найден для строки печати")
            continue
        obj.payer_line = payer_line
        session.add(obj)
        report.payer_lines += 1
    session.flush()


def run_import(
    file_path: Path,
    since: tuple[int, int],
    until: tuple[int, int] | None,
    print_file: Path | None,
    apply: bool,
) -> ImportReport:
    report = ImportReport(mode="apply" if apply else "dry-run")
    report.since = f"{since[0]}-{since[1]:02d}"
    engine = get_engine()
    with Session(engine) as session:
        for sheet in read_workbook(file_path):
            if sheet.name == TAX_SHEET:
                import_taxes(session, sheet, report)
            elif sheet.name in SHEET_OBJECTS:
                import_sheet(session, sheet, since, until, report)
            else:
                report.warnings.append(f"лист «{sheet.name}» не ЖКХ и не налоги — пропущен")
        if print_file is not None:
            import_payer_lines(session, print_file, report)
        if apply:
            session.commit()
        else:
            session.rollback()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Импорт начислений и налогов из .ods")
    parser.add_argument("--file", required=True, help="путь к Начисления.ods")
    parser.add_argument("--print-file", help="путь к «Общий расчет - Распечатать.ods»")
    parser.add_argument("--since", default="2026-11", help="первый период, YYYY-MM")
    parser.add_argument("--until", help="последний период, YYYY-MM")
    parser.add_argument(
        "--apply", action="store_true", help="записать в базу (по умолчанию сухой прогон)"
    )
    args = parser.parse_args(argv)

    since = parse_period(args.since)
    until = parse_period(args.until) if args.until else None
    print_file = Path(args.print_file).expanduser() if args.print_file else None
    report = run_import(Path(args.file).expanduser(), since, until, print_file, args.apply)
    print(report.to_json())
    return 0


if __name__ == "__main__":
    sys.exit(main())

