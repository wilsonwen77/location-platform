"""TDX 國道即時路況 adapter（P1 選配）：CongestionLevel/VD→路段壅塞權重（CongestionModel）。

分級啟用（規格 23 §二）：TDX 需免費金鑰走環境變數（TDX_CLIENT_ID/TDX_CLIENT_SECRET）；
**無金鑰→快照/mock fallback**（demo/dev 零金鑰可跑）。去識別：只用聚合路段壅塞等級，無車輛/個人資料。
現勢度誠實標註：source 標記（tdx=即時、snapshot=快照、mock=示範）隨模型回傳供上層標示。

本 adapter 不在 import/load 時對外抓取（測試不依賴即時網路）；即時抓取由 scripts/tdx_fetch.py 落快照後，
再由 load_snapshot 讀入（快照固定→確定性）。tdx_live_or_none 僅在明確要求且有金鑰時嘗試，失敗一律回 None→fallback。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List, Optional

from ..ports import CongestionModel

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SNAPSHOT = PLATFORM_ROOT / "data" / "civildef" / "congestion" / "taipei_congestion_snapshot.json"
DEFAULT_SECTION_COORDS = PLATFORM_ROOT / "data" / "civildef" / "congestion" / "freeway_section_coords.json"


def _load_section_coords(path: Optional[Path] = None):
    """讀國道路段 SectionID→(lat,lng) 對照表（供 TDX 即時壅塞定位）。缺檔→回 None（caller 不定位）。"""
    p = Path(path) if path is not None else DEFAULT_SECTION_COORDS
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    secs = raw.get("sections") if isinstance(raw, dict) else None
    if not isinstance(secs, dict):
        return None
    return {str(k): (float(v[0]), float(v[1])) for k, v in secs.items()
            if isinstance(v, (list, tuple)) and len(v) == 2}

# mock 壅塞點（台北都會示範；確定性）：模擬國道重點壅塞段。等級 1..5。
_MOCK_HOTSPOTS: List[dict] = [
    {"lat": 25.0600, "lng": 121.5600, "radius_km": 3.0, "level": 4.0, "name": "市中心環路"},
    {"lat": 25.1200, "lng": 121.4800, "radius_km": 2.5, "level": 3.0, "name": "北環段"},
    {"lat": 24.9800, "lng": 121.5400, "radius_km": 2.5, "level": 2.0, "name": "南向交流道"},
]


def mock_congestion(*, level_scale: float = 0.25) -> CongestionModel:
    """確定性 mock 壅塞模型（無金鑰/示範用）。"""
    return CongestionModel(_MOCK_HOTSPOTS, level_scale=level_scale, source="mock")


def load_snapshot(path: Optional[Path] = None, *, level_scale: float = 0.25) -> CongestionModel:
    """讀快照 JSON（{hotspots:[{lat,lng,radius_km,level(嚴重度0..),...}], captured_at}）→ CongestionModel。

    缺檔→拋 FileNotFoundError（caller fallback）。captured_at 傳遞供現勢度揭露。壞元素由 CongestionModel 驗證拋錯。
    """
    p = Path(path) if path is not None else DEFAULT_SNAPSHOT
    raw = json.loads(Path(p).read_text(encoding="utf-8"))
    hotspots = raw.get("hotspots") if isinstance(raw, dict) else raw
    captured_at = raw.get("captured_at") if isinstance(raw, dict) else None
    if not isinstance(hotspots, list):
        raise ValueError("壅塞快照格式錯誤：需 hotspots 陣列")
    return CongestionModel(hotspots, level_scale=level_scale, source="snapshot", captured_at=captured_at)


def tdx_credentials_present() -> bool:
    """是否備妥 TDX 金鑰（環境變數）。"""
    return bool(os.environ.get("TDX_CLIENT_ID") and os.environ.get("TDX_CLIENT_SECRET"))


def tdx_live_or_none(*, level_scale: float = 0.25) -> Optional[CongestionModel]:
    """有金鑰時嘗試即時抓 TDX（委由 scripts.tdx_fetch）；無金鑰或任何失敗→回 None（caller fallback）。

    不在此硬編金鑰、不讓測試依賴網路；即時路徑僅於明確要求且有金鑰時使用。
    """
    if not tdx_credentials_present():
        return None
    try:
        import sys
        if str(PLATFORM_ROOT) not in sys.path:
            sys.path.insert(0, str(PLATFORM_ROOT))
        from scripts.tdx_fetch import fetch_congestion_hotspots  # type: ignore
        # 傳入路段座標表，TDX Live/Freeway 的 SectionID 才能定位成地理熱點（否則回 []）。
        section_coords = _load_section_coords()
        hotspots = fetch_congestion_hotspots(section_coords)
        if not hotspots:
            return None
        import datetime
        return CongestionModel(hotspots, level_scale=level_scale, source="tdx",
                               captured_at=datetime.datetime.now().astimezone().isoformat())
    except Exception:  # noqa: BLE001
        return None


def resolve_congestion(*, prefer_live: bool = True, snapshot_path: Optional[Path] = None,
                       level_scale: float = 0.25) -> CongestionModel:
    """壅塞來源解析（分級 fallback）：有金鑰且 prefer_live→TDX 即時；否則快照（存在）；再否則 mock。

    一律回可用 CongestionModel（source 誠實標註）；確定性（除即時 TDX 外）。
    """
    if prefer_live:
        live = tdx_live_or_none(level_scale=level_scale)
        if live is not None:
            return live
    try:
        return load_snapshot(snapshot_path, level_scale=level_scale)
    except Exception:  # noqa: BLE001
        return mock_congestion(level_scale=level_scale)


class TdxCongestionSource:
    """RoadCongestionSource 實作：TDX 即時→快照→mock 分級 fallback。"""

    def __init__(self, *, prefer_live: bool = True, snapshot_path: Optional[Path] = None,
                 level_scale: float = 0.25) -> None:
        self._prefer_live = prefer_live
        self._snapshot_path = snapshot_path
        self._k = level_scale

    def load_congestion(self) -> CongestionModel:
        return resolve_congestion(prefer_live=self._prefer_live,
                                  snapshot_path=self._snapshot_path, level_scale=self._k)
