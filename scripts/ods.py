"""Минимальное чтение ODS: zipfile + ElementTree, без внешних зависимостей.

Правило контура: файлы `.ods` не дампить в терминал — только эта библиотека
и отчёты без персональных данных.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET

NS_TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
NS_OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
NS_TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"

T_TABLE = f"{{{NS_TABLE}}}table"
T_ROW = f"{{{NS_TABLE}}}table-row"
T_CELL = f"{{{NS_TABLE}}}table-cell"
T_COVERED = f"{{{NS_TABLE}}}covered-table-cell"
A_REPEAT_ROWS = f"{{{NS_TABLE}}}number-rows-repeated"
A_REPEAT_COLS = f"{{{NS_TABLE}}}number-columns-repeated"
A_NAME = f"{{{NS_TABLE}}}name"
A_VALUE = f"{{{NS_OFFICE}}}value"
A_DATE = f"{{{NS_OFFICE}}}date-value"
A_FORMULA = f"{{{NS_TABLE}}}formula"
T_P = f"{{{NS_TEXT}}}p"

MONTH_STEMS = (
    ("январ", 1),
    ("феврал", 2),
    ("март", 3),
    ("апрел", 4),
    ("июн", 6),
    ("июл", 7),
    ("август", 8),
    ("сентябр", 9),
    ("октябр", 10),
    ("ноябр", 11),
    ("декабр", 12),
)
MAY_RE = re.compile(r"ма[йя]")
YEAR_RE = re.compile(r"(20\d{2})")

FIELD_ALIASES: dict[str, str] = {}


def normalize_label(text: str) -> str:
    text = text.strip().lower().replace("ё", "е")
    text = re.sub(r"\s+", " ", text)
    return text.replace("*", "").strip()


def _aliases(field_name: str, labels: tuple[str, ...]) -> None:
    for label in labels:
        FIELD_ALIASES[normalize_label(label)] = field_name


_aliases("prev", ("Пред",))
_aliases("cur", ("Тек",))
_aliases("consumption", ("Расход",))
_aliases("rate", ("Тариф",))
_aliases("amount", ("Сумма", "Сумма к оплате", "Сумма текущего месяца"))
_aliases("debt", ("Долг/переплата", "Долг", "Перерасчет", "Перерасчёт"))
_aliases("prior_due", ("К оплате на начало",))
_aliases("penalty", ("Пеня", "Пени"))
_aliases("paid", ("Оплатил", "Оплачено", "Я оплатил"))
_aliases("rest", ("Остаток",))
_aliases("reported_by", ("Передал показания",))
_aliases("payment_method", ("Банк", "Способ оплаты"))
_aliases("receipt", ("Квитанция", "Наличие квитанции"))
_aliases("paid_on", ("Дата оплаты", "Оплатил, дата"))
_aliases("account", ("Л/С ИНН", "ЛС / ИНН", "Л/С", "ЛС", "Лицевой счет"))


@dataclass(slots=True)
class Cell:
    text: str = ""
    number: Decimal | None = None
    date: date | None = None
    formula: str | None = None

    @property
    def empty(self) -> bool:
        return not self.text and self.number is None and self.date is None


@dataclass(slots=True)
class Row:
    cells: list[Cell] = field(default_factory=list)

    def cell(self, index: int) -> Cell:
        if 0 <= index < len(self.cells):
            return self.cells[index]
        return Cell()

    def first_text(self) -> str:
        for cell in self.cells:
            if cell.text:
                return cell.text
        return ""


@dataclass(slots=True)
class Sheet:
    name: str
    rows: list[Row]


def col_letter(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _cell_text(cell: ET.Element) -> str:
    parts = []
    for paragraph in cell.iter(T_P):
        text = "".join(paragraph.itertext()).strip()
        if text:
            parts.append(text)
    return "\n".join(parts)


def _read_cell(cell: ET.Element) -> Cell:
    raw_number = cell.get(A_VALUE)
    number = None
    if raw_number is not None:
        try:
            number = Decimal(raw_number)
        except InvalidOperation:
            number = None
    parsed_date = None
    raw_date = cell.get(A_DATE)
    if raw_date:
        try:
            parsed_date = date.fromisoformat(raw_date[:10])
        except ValueError:
            parsed_date = None
    return Cell(
        text=_cell_text(cell),
        number=number,
        date=parsed_date,
        formula=cell.get(A_FORMULA),
    )


def read_workbook(path: str | Path) -> list[Sheet]:
    """Читает все листы книги. В терминал ничего не печатает."""
    with zipfile.ZipFile(path) as archive:
        content = archive.read("content.xml")
    root = ET.fromstring(content)
    sheets: list[Sheet] = []
    for table in root.iter(T_TABLE):
        rows: list[Row] = []
        for row in table.findall(T_ROW):
            repeat_rows = min(int(row.get(A_REPEAT_ROWS, "1")), 2500)
            cells: list[Cell] = []
            for cell in row:
                if cell.tag not in (T_CELL, T_COVERED):
                    continue
                repeat_cols = min(int(cell.get(A_REPEAT_COLS, "1")), 60)
                if cell.tag == T_COVERED:
                    cells.extend(Cell() for _ in range(repeat_cols))
                    continue
                cells.append(_read_cell(cell))
                cells.extend(Cell() for _ in range(repeat_cols - 1))
            for _ in range(repeat_rows):
                rows.append(Row(cells=list(cells)))
        sheets.append(Sheet(name=table.get(A_NAME, ""), rows=rows))
    return sheets


def month_of(text: str) -> int | None:
    lowered = text.strip().lower().replace("ё", "е")
    for stem, number in MONTH_STEMS:
        if stem in lowered:
            return number
    if MAY_RE.search(lowered):
        return 5
    return None


def year_of(text: str) -> int | None:
    match = YEAR_RE.search(text)
    return int(match.group(1)) if match else None


def header_map(row: Row) -> dict[str, int]:
    """Поле модели → индекс колонки по подписям строки."""
    mapping: dict[str, int] = {}
    for index, cell in enumerate(row.cells):
        key = normalize_label(cell.text)
        if not key:
            continue
        field_name = FIELD_ALIASES.get(key)
        if field_name and field_name not in mapping:
            mapping[field_name] = index
    return mapping


def is_header_row(row: Row) -> bool:
    labels = {normalize_label(cell.text) for cell in row.cells if cell.text}
    return "пред" in labels and "тек" in labels


def is_total_row(row: Row) -> bool:
    text = row.first_text().strip().lower().replace("ё", "е")
    return text.startswith("итого")


@dataclass(slots=True)
class ServiceLine:
    title: str
    account: str = ""
    values: dict[str, object] = field(default_factory=dict)


@dataclass(slots=True)
class MonthBlock:
    sheet: str
    row_number: int
    year: int
    month: int
    title: str
    services: list[ServiceLine] = field(default_factory=list)
    total: dict[str, object] = field(default_factory=dict)

    @property
    def filled_numbers(self) -> int:
        count = 0
        for line in self.services:
            for value in line.values.values():
                if isinstance(value, Decimal) and value != 0:
                    count += 1
        return count


def _cell_value(cell: Cell) -> object:
    if cell.number is not None:
        return cell.number
    if cell.date is not None:
        return cell.date
    text = cell.text.strip()
    return text or None


DATE_RE = re.compile(r"(\d{1,2})[.\-/](\d{1,2})(?:[.\-/](\d{2,4}))?")


def date_from_text(text: str, default_year: int, default_month: int) -> date | None:
    """Достаёт дату из текста вида «12.11.2026» / «12.11» / «12.11.26»."""
    match = DATE_RE.search(text or "")
    if not match:
        return None
    day, month = int(match.group(1)), int(match.group(2))
    raw_year = match.group(3)
    if raw_year:
        year = int(raw_year) + (2000 if len(raw_year) == 2 else 0)
    else:
        year = default_year
    try:
        return date(year, month, day)
    except ValueError:
        if not raw_year:
            try:
                return date(default_year, default_month, day)
            except ValueError:
                return None
        return None


def iter_month_blocks(sheet: Sheet) -> list[MonthBlock]:
    """Разбирает лист на месячные блоки по заголовкам «Пред/Тек»."""
    blocks: list[MonthBlock] = []
    sheet_fields: dict[str, int] = {}
    index = 0
    rows = sheet.rows
    while index < len(rows):
        row = rows[index]
        if not is_header_row(row):
            index += 1
            continue
        fields = header_map(row)
        for name, column in fields.items():
            sheet_fields.setdefault(name, column)
        month_cell = row.cell(0)
        month = month_of(month_cell.text)
        year = year_of(month_cell.text)
        if month is None or year is None:
            index += 1
            continue

        block = MonthBlock(
            sheet=sheet.name,
            row_number=index + 1,
            year=year,
            month=month,
            title=" ".join(month_cell.text.split()),
        )
        all_fields = dict(sheet_fields)
        all_fields.update(fields)
        cursor = index + 1
        while cursor < len(rows):
            line_row = rows[cursor]
            if is_header_row(line_row):
                break
            if is_total_row(line_row):
                for name, column in all_fields.items():
                    value = _cell_value(line_row.cell(column))
                    if value is not None:
                        block.total[name] = value
                cursor += 1
                break
            title = " ".join(line_row.cell(0).text.split())
            if title and len(title) <= 80:
                line = ServiceLine(title=title)
                for name, column in all_fields.items():
                    value = _cell_value(line_row.cell(column))
                    if value is None:
                        continue
                    if name == "account":
                        line.account = str(value)
                    elif name == "reported_by" or name == "payment_method":
                        line.values[name] = str(value)
                    else:
                        line.values[name] = value
                if line.values or line.account:
                    block.services.append(line)
            cursor += 1

        if block.services:
            blocks.append(block)
        index = max(cursor, index + 1)
    return blocks

