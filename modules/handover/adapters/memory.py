from __future__ import annotations
from typing import Dict, Optional
from ..domain import Handover


class MemoryHandoverRepository:
    """測試用 adapter；正式 SQL/RLS adapter 另行施工。"""
    def __init__(self) -> None:
        self._rows: Dict[str, Handover] = {}

    def get(self, handover_id: str) -> Optional[Handover]:
        return self._rows.get(handover_id)

    def save(self, handover: Handover) -> None:
        self._rows[handover.id] = handover
