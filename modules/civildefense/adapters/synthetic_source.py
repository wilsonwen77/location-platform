"""合成人口 fallback adapter（旗標 off 或無真資料時）：包現有 demo fixture 為 PopulationGridSource。

旗標 off 路徑沿用既有 demo 合成人口（確定性 LCG，非真人），確保與既有 evac-demo **位元一致**（回歸不破）。
壅塞 fallback＝None（不套壅塞），同屬旗標 off 時的位元一致保證。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import List, Optional, Tuple

from ..domain import PopCell, Shelter

PLATFORM_ROOT = Path(__file__).resolve().parents[3]


class SyntheticPopulationSource:
    """PopulationGridSource 實作：既有 demo 合成人口（需 shelters 以定 bbox；與既有 demo 行為一致）。"""

    source = "synthetic-lcg"

    def __init__(self, shelters: List[Shelter], *, cells: int = 60, seed: int = 20261031) -> None:
        self._shelters = shelters
        self._cells = cells
        self._seed = seed

    def load_population(self, *, bbox: Optional[Tuple[float, float, float, float]] = None) -> List[PopCell]:
        if str(PLATFORM_ROOT) not in sys.path:
            sys.path.insert(0, str(PLATFORM_ROOT))
        from scripts.civildef_demo_fixture import synthetic_population  # type: ignore
        # 與既有 demo 完全相同呼叫（bbox 由 shelters 內部決定）→位元一致。
        return synthetic_population(self._shelters, seed=self._seed, cells=self._cells)
