"""民防 demo 資料門埠（標準介面）：避難所、人口格點、路網壅塞來源。

資料門模式（規格 23 §二）：每個外部源一個 adapter（抓取→正規化→去識別/聚合→落標準格式），
核心演算法只吃這裡的標準介面、不綁特定源。去識別/聚合在 adapter 內完成；本層只有聚合格點/等級，無真人個資。
"""
from __future__ import annotations

import math
from typing import List, Optional, Protocol, Tuple

from .domain import PopCell, Shelter


class ShelterSource(Protocol):
    def list_shelters(self) -> List[Shelter]:
        """回避難所清單（demo：開放資料 geojson；非個資）。"""
        ...


class PopulationGridSource(Protocol):
    """人口格點標準來源：回聚合人口格點（PopCell；lat/lng/population/risk）。

    實作可為 WorldPop/GHSL 網格人口（真資料主力）或合成 fallback。只回聚合格點，不含真人個資/個體定位。
    """

    def load_population(self, *, bbox: Optional[Tuple[float, float, float, float]] = None) -> List[PopCell]:
        """回人口格點清單；bbox=(min_lng,min_lat,max_lng,max_lat) 可選裁切。確定性（同源同參數同輸出）。"""
        ...


class RoadCongestionSource(Protocol):
    """路網壅塞標準來源：回壅塞模型（供疏散成本加權）。

    實作可為 TDX 國道即時路況（選配、需金鑰）或快照/mock fallback（無金鑰）。只回路段等級，不含個資。
    """

    def load_congestion(self) -> "CongestionModel":
        """回壅塞模型（確定性：同快照同輸出）。"""
        ...


class CongestionModel:
    """壅塞模型：給定路線（起點→終點）回 >=1 的成本倍率（1.0＝暢通）。

    去識別：只用聚合路段壅塞等級，不含車輛/個人資料。確定性純函式（同模型同輸入同輸出）。
    **近似法（誠實標註）**：以路線**直線中點**落在壅塞點影響半徑內取最高「嚴重度」換算倍率，非真實路網/路段相交。
    `level`＝壅塞嚴重度（0＝暢通→不加權；數值越大越嚴重），非 TDX 原始 CongestionLevel（1=暢通）——
    TDX 原始等級由 adapter 先正規化為嚴重度（見 road_congestion/tdx_fetch）。無壅塞點→恆回 1.0（保旗標 off 位元一致）。
    """

    _MAX_SEVERITY = 4.0   # 正規化嚴重度上限（0=暢通..4=封閉/停滯）；超出一律 clamp。
    _MAX_SCALE = 100.0    # level_scale 上限（防溢位→factor inf）。

    def __init__(self, hotspots: Optional[List[dict]] = None, *, level_scale: float = 0.25,
                 source: str = "none", captured_at: Optional[str] = None,
                 method: str = "route-midpoint-approx") -> None:
        if (isinstance(level_scale, bool) or not isinstance(level_scale, (int, float))
                or not math.isfinite(level_scale) or level_scale < 0 or level_scale > self._MAX_SCALE):
            raise ValueError("level_scale 須為 0..%g 的有限數值（非 bool）" % self._MAX_SCALE)
        norm: List[dict] = []
        for h in (hotspots or []):
            try:
                for k in ("lat", "lng", "radius_km", "level"):
                    if isinstance(h.get(k), bool):  # 拒 bool（避免 True→1.0 混淆）
                        raise ValueError("壅塞點 %s 不可為 bool" % k)
                lat, lng = float(h["lat"]), float(h["lng"])
                r, lvl = float(h["radius_km"]), float(h["level"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("壅塞點格式錯誤（需 lat/lng/radius_km/level 數值、非 bool）: %r" % (h,)) from exc
            if not (math.isfinite(lat) and math.isfinite(lng) and math.isfinite(r) and math.isfinite(lvl)):
                raise ValueError("壅塞點含非有限數值")
            if not (-90 <= lat <= 90 and -180 <= lng <= 180) or r < 0 or lvl < 0:
                raise ValueError("壅塞點座標/半徑/嚴重度超出有效範圍")
            lvl = min(lvl, self._MAX_SEVERITY)  # 嚴重度上限 clamp（防誇大/溢位）
            norm.append({"lat": lat, "lng": lng, "radius_km": r, "level": lvl})
        self._hotspots = norm
        self._k = float(level_scale)
        self.source = source  # "tdx" | "snapshot" | "mock" | "none"（誠實標註現勢度/來源）
        self.captured_at = captured_at  # 快照/即時擷取時間（現勢度揭露；可 None）
        self.method = method

    def factor(self, lat1: float, lng1: float, lat2: float, lng2: float) -> float:
        """路線（起→終）壅塞倍率 >=1（直線中點近似）。無命中/無熱點→1.0。純確定性。"""
        if not self._hotspots:
            return 1.0
        from .domain import haversine_km
        mlat, mlng = (lat1 + lat2) / 2.0, (lng1 + lng2) / 2.0
        worst = 0.0
        for h in self._hotspots:
            d = haversine_km(mlat, mlng, h["lat"], h["lng"])
            if d <= h["radius_km"]:
                worst = max(worst, h["level"])
        return max(1.0, 1.0 + self._k * worst)  # 契約：factor 恆 >=1（防禦性 clamp）

    def __eq__(self, other: object) -> bool:  # 便於測試比對確定性
        return (isinstance(other, CongestionModel) and self._hotspots == other._hotspots
                and self._k == other._k and self.source == other.source
                and self.captured_at == other.captured_at and self.method == other.method)
