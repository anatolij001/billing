"""Сборка минимального .ods для тестов (без LibreOffice)."""

from __future__ import annotations

import struct  # noqa: F401  (оставлено для генерации PNG в соседних скриптах)
import zipfile
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

CONTENT_HEAD = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<office:document-content'
    ' xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0"'
    ' xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"'
    ' xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"'
    ' office:version="1.2">'
    "<office:body><office:spreadsheet>"
)
CONTENT_TAIL = "</office:spreadsheet></office:body></office:document-content>"

MANIFEST = """<?xml version="1.0" encoding="UTF-8"?>
<manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">
 <manifest:file-entry manifest:full-path="/"
  manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>
 <manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>
</manifest:manifest>
"""


@dataclass(slots=True)
class Repeat:
    value: object
    times: int


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _cell(value: object) -> str:
    if isinstance(value, Repeat):
        return (
            f'<table:table-cell table:number-columns-repeated="{value.times}">'
            f"{_cell_body(value.value)}</table:table-cell>"
        )
    attrs, body = _cell_parts(value)
    return f"<table:table-cell{attrs}>{body}</table:table-cell>"


def _cell_parts(value: object) -> tuple[str, str]:
    if value is None:
        return "", ""
    if isinstance(value, date):
        return (
            f' office:value-type="date" office:date-value="{value.isoformat()}"',
            f"<text:p>{value:%d.%m.%Y}</text:p>",
        )
    if isinstance(value, (int, float, Decimal)):
        return f' office:value-type="float" office:value="{value}"', f"<text:p>{value}</text:p>"
    paragraphs = str(value).split("\n")
    return "", "".join(f"<text:p>{_escape(p)}</text:p>" for p in paragraphs)


def _cell_body(value: object) -> str:
    return _cell_parts(value)[1]


def _row(values: list[object]) -> str:
    return "<table:table-row>" + "".join(_cell(v) for v in values) + "</table:table-row>"


def build_ods(path: Path, sheets: dict[str, list[list[object]]]) -> Path:
    parts = [CONTENT_HEAD]
    for name, rows in sheets.items():
        parts.append(f'<table:table table:name="{_escape(name)}">')
        parts.extend(_row(row) for row in rows)
        parts.append("</table:table>")
    parts.append(CONTENT_TAIL)
    content = "".join(parts)

    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            zipfile.ZipInfo("mimetype"),
            "application/vnd.oasis.opendocument.spreadsheet",
            compress_type=zipfile.ZIP_STORED,
        )
        archive.writestr("META-INF/manifest.xml", MANIFEST)
        archive.writestr("content.xml", content)
    return path


def sample_accruals_workbook(path: Path) -> Path:
    """Синтетическая книга: один месяц ЖКХ и лист налогов (все данные вымышленные)."""
    header = [
        "ЯНВАРЬ 2025",
        "Пред",
        "Тек",
        "Расход",
        "Тариф",
        "Долг/переплата",
        "Сумма",
        "Банк",
        "Квитанция",
        "Передал показания",
    ]
    sheets = {
        "Кутепов АИ": [
            header,
            [
                "СВЕТ",
                0,
                114,
                114,
                Decimal("6.53"),
                0,
                Decimal("744.42"),
                "ВТБ",
                "есть",
                "15.01.2025",
            ],
            ["ВОДА", 0, 10, 10, Decimal("55.32"), 0, Decimal("553.20"), "", "", ""],
            ["ИТОГО", None, None, None, None, None, Decimal("1297.62"), None, None, None],
            [
                "ФЕВРАЛЬ 2025",
                "Пред",
                "Тек",
                "Расход",
                "Тариф",
                "Долг/переплата",
                "Сумма",
            ],
            ["СВЕТ", 114, 120, 6, Decimal("6.53"), 0, Decimal("39.18")],
            ["ИТОГО", None, None, None, None, None, Decimal("39.18")],
        ],
        "Налоги": [
            ["Год", "Плательщик", "Объект", "Налог начислен", "Оплата", "дата"],
            [None, None, None, "сумма, р.", "сумма, р.", "дата"],
            [2024, "Тестовый Плательщик", "Земля — Тест", 1000, None, None],
            ["ИТОГО:", None, None, 1000, 500, date(2025, 10, 6)],
        ],
    }
    return build_ods(path, sheets)


__all__ = ["Repeat", "build_ods", "sample_accruals_workbook"]
