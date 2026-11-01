"""inventory 對外 port；正式 SQL adapter 必須實作這些邊界。"""
from __future__ import annotations
from typing import Optional, Protocol
from .domain import InventorySession


class InventoryRepository(Protocol):
    def get(self, session_id: str) -> Optional[InventorySession]: ...
    def save(self, session: InventorySession) -> None: ...
