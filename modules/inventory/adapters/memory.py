from __future__ import annotations
from typing import Dict, Optional
from ..domain import InventorySession


class MemoryInventoryRepository:
    """測試用 adapter；不代表正式資料庫已完成。"""
    def __init__(self) -> None:
        self._rows: Dict[str, InventorySession] = {}

    def get(self, session_id: str) -> Optional[InventorySession]:
        return self._rows.get(session_id)

    def save(self, session: InventorySession) -> None:
        self._rows[session.id] = session
