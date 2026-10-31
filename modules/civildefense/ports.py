"""民防 demo 埠（極簡）：避難所來源介面。demo 以 geojson fixture 實作；未來真資料另接。"""
from __future__ import annotations

from typing import List, Protocol

from .domain import Shelter


class ShelterSource(Protocol):
    def list_shelters(self) -> List[Shelter]:
        """回避難所清單（demo：開放資料 geojson；非個資）。"""
        ...
