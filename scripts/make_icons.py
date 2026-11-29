"""Генерация PNG-иконок PWA без внешних зависимостей (zlib + struct)."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

GREEN = (31, 95, 63)
WHITE = (246, 248, 247)


def _png(path: Path, size: int) -> None:
    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + kind
            + data
            + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        )

    rows = []
    centre = size / 2
    inner = size * 0.2
    for y in range(size):
        row = bytearray()
        for x in range(size):
            dx, dy = x - centre, y - centre
            distance = (dx * dx + dy * dy) ** 0.5
            row.extend(WHITE if distance <= inner else GREEN)
        rows.append(b"\x00" + bytes(row))

    raw = b"".join(rows)
    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
    path.write_bytes(data)


def main() -> int:
    target = Path(__file__).resolve().parents[1] / "app" / "static" / "icons"
    target.mkdir(parents=True, exist_ok=True)
    for size in (192, 512):
        _png(target / f"icon-{size}.png", size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
