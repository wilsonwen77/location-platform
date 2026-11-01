"""跨模組共用的安全 CSV 輸出器；固定欄位順序，避免不同頁面各自實作。"""
from __future__ import annotations
from typing import Iterable, Mapping, Sequence

def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    return '"' + text.replace('"', '""') + '"' if any(c in text for c in ',\r\n"') else text

def serialize_rows(rows: Iterable[Mapping[str, object]], columns: Sequence[str]) -> str:
    rows = list(rows)
    lines = [','.join(_cell(c) for c in columns)]
    lines.extend(','.join(_cell(row.get(c)) for c in columns) for row in rows)
    return '\ufeff' + '\r\n'.join(lines) + '\r\n'
