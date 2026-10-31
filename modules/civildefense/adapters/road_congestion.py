"""國道路況 adapter：路段壅塞→CongestionModel。**免金鑰為主**（高公局 NFB 開放資料）。

重大更新（勘查結論）：國道即時壅塞可由高公局(NFB) TISVCloud **免金鑰**公共開放資料取得——
SectionShape（SectionID→座標）＋LiveTraffic（SectionID→CongestionLevel），同 MOTC2.0 標準。
故 civildef 即時路況**不需 TDX 金鑰**。去識別：只用聚合路段等級/幾何，無車輛/個人資料。

分級 fallback（確定性、離線安全）：
  prefer_live（opt-in、會觸網路）：NFB 免金鑰即時 → TDX（需金鑰，備援）；
  離線預設：NFB bundled 真快照（SectionShape 座標＋LiveTraffic 快照 join）→ 手製 taipei 快照 → mock。
API 伺服預設用 bundled NFB 真快照（真資料、確定性、零金鑰、不每請求觸網路）；快照由 scripts/nfb_freeway_fetch.py 刷新。
現勢度以 captured_at 誠實標註；嚴重度 0=暢通。
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from ..ports import CongestionModel

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
_CONG_DIR = PLATFORM_ROOT / "data" / "civildef" / "congestion"
DEFAULT_SNAPSHOT = _CONG_DIR / "taipei_congestion_snapshot.json"           # 手製示範（back-compat）
DEFAULT_SECTION_COORDS = _CONG_DIR / "freeway_section_coords.json"          # NFB 真實路段座標表
DEFAULT_NFB_SNAPSHOT = _CONG_DIR / "nfb_livetraffic_snapshot.json"          # NFB 真實 LiveTraffic 快照

# mock 壅塞點（示範；確定性）。level＝正規化嚴重度（0=暢通）。
_MOCK_HOTSPOTS: List[dict] = [
    {"lat": 25.0600, "lng": 121.5600, "radius_km": 3.0, "level": 3.0, "name": "市中心環路"},
    {"lat": 25.1200, "lng": 121.4800, "radius_km": 2.5, "level": 2.0, "name": "北環段"},
    {"lat": 24.9800, "lng": 121.5400, "radius_km": 2.5, "level": 1.0, "name": "南向交流道"},
]


def mock_congestion(*, level_scale: float = 0.25) -> CongestionModel:
    """確定性 mock 壅塞模型（最終 fallback）。"""
    return CongestionModel(_MOCK_HOTSPOTS, level_scale=level_scale, source="mock")


def _load_section_coords(path: Optional[Path] = None) -> Optional[Dict[str, Tuple[float, float]]]:
    """讀國道路段 SectionID→(lat,lng) 對照表（NFB 真實幾何）。缺檔/壞檔→None。"""
    p = Path(path) if path is not None else DEFAULT_SECTION_COORDS
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    secs = raw.get("sections") if isinstance(raw, dict) else None
    if not isinstance(secs, dict):
        return None
    out: Dict[str, Tuple[float, float]] = {}
    for k, v in secs.items():
        if not (isinstance(v, (list, tuple)) and len(v) == 2):
            continue
        try:
            lat, lng = float(v[0]), float(v[1])
        except Exception:  # noqa: BLE001  壞座標逐項跳過（含 OverflowError 等；不整體拋→可降級）
            continue
        # 有限值＋經緯度範圍檢查：NaN/Inf/越界一律跳過（避免污染模型）。
        if not (math.isfinite(lat) and math.isfinite(lng) and -90 <= lat <= 90 and -180 <= lng <= 180):
            continue
        out[str(k)] = (lat, lng)
    return out or None


def load_snapshot(path: Optional[Path] = None, *, level_scale: float = 0.25) -> CongestionModel:
    """讀手製示範快照 JSON（{hotspots:[...], captured_at}）→ CongestionModel。缺檔→FileNotFoundError。"""
    p = Path(path) if path is not None else DEFAULT_SNAPSHOT
    raw = json.loads(p.read_text(encoding="utf-8"))
    hotspots = raw.get("hotspots") if isinstance(raw, dict) else raw
    captured_at = raw.get("captured_at") if isinstance(raw, dict) else None
    if not isinstance(hotspots, list):
        raise ValueError("壅塞快照格式錯誤：需 hotspots 陣列")
    return CongestionModel(hotspots, level_scale=level_scale, source="snapshot", captured_at=captured_at)


def load_nfb_snapshot(live_path: Optional[Path] = None, coords_path: Optional[Path] = None,
                      *, level_scale: float = 0.25) -> Optional[CongestionModel]:
    """讀 NFB bundled 真快照（LiveTraffic）＋路段座標 join→CongestionModel(source=nfb-snapshot)。缺檔/空→None。"""
    import sys
    if str(PLATFORM_ROOT) not in sys.path:
        sys.path.insert(0, str(PLATFORM_ROOT))
    try:
        from scripts.nfb_freeway_fetch import build_hotspots  # type: ignore
    except Exception:  # noqa: BLE001
        return None
    coords = _load_section_coords(coords_path)
    lp = Path(live_path) if live_path is not None else DEFAULT_NFB_SNAPSHOT
    try:
        raw = json.loads(lp.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return None
    live = raw.get("live") if isinstance(raw, dict) else None
    captured_at = raw.get("captured_at") if isinstance(raw, dict) else None
    if not coords or not isinstance(live, list):
        return None
    try:
        hotspots = build_hotspots(coords, live)
        if not hotspots:
            return None
        return CongestionModel(hotspots, level_scale=level_scale, source="nfb-snapshot", captured_at=captured_at)
    except Exception:  # noqa: BLE001  壞快照（壞座標/等級）→降級（回 None，由 resolve 走 taipei/mock）
        return None


def nfb_live_or_none(*, level_scale: float = 0.25) -> Optional[CongestionModel]:
    """高公局 NFB 免金鑰即時（opt-in；會觸網路）：抓 SectionShape＋LiveTraffic→join→熱點。任何失敗→None。"""
    import sys
    if str(PLATFORM_ROOT) not in sys.path:
        sys.path.insert(0, str(PLATFORM_ROOT))
    try:
        from scripts.nfb_freeway_fetch import build_hotspots, fetch_live, fetch_section_coords  # type: ignore
        coords = fetch_section_coords()
        live = fetch_live()
        hotspots = build_hotspots(coords, live)
        if not hotspots:
            return None
        import datetime
        return CongestionModel(hotspots, level_scale=level_scale, source="nfb-live",
                               captured_at=datetime.datetime.now().astimezone().isoformat())
    except Exception:  # noqa: BLE001
        return None


# ---- TDX（需金鑰）備援：NFB 免金鑰已足夠，此路徑保留為選配 -------------------------
TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDX/protocol/openid-connect/token"


def tdx_credentials_present() -> bool:
    return bool(os.environ.get("TDX_CLIENT_ID") and os.environ.get("TDX_CLIENT_SECRET"))


def tdx_live_or_none(*, level_scale: float = 0.25) -> Optional[CongestionModel]:
    """TDX（需金鑰）即時——備援路徑；無金鑰/失敗→None。NFB 免金鑰為主，此處非必要。"""
    if not tdx_credentials_present():
        return None
    try:
        import sys
        if str(PLATFORM_ROOT) not in sys.path:
            sys.path.insert(0, str(PLATFORM_ROOT))
        from scripts.tdx_fetch import fetch_congestion_hotspots  # type: ignore
        hotspots = fetch_congestion_hotspots(_load_section_coords())
        if not hotspots:
            return None
        import datetime
        return CongestionModel(hotspots, level_scale=level_scale, source="tdx",
                               captured_at=datetime.datetime.now().astimezone().isoformat())
    except Exception:  # noqa: BLE001
        return None


def resolve_congestion(*, prefer_live: bool = False, snapshot_path: Optional[Path] = None,
                       level_scale: float = 0.25) -> CongestionModel:
    """壅塞來源解析（分級 fallback、離線安全）。

    prefer_live（opt-in、觸網路）：NFB 免金鑰即時 → TDX（金鑰，備援）。
    離線預設：NFB bundled 真快照 → 手製 taipei 快照 → mock。一律回可用 CongestionModel（source 誠實標註）。
    """
    if prefer_live:
        live = nfb_live_or_none(level_scale=level_scale)
        if live is not None:
            return live
        tdx = tdx_live_or_none(level_scale=level_scale)
        if tdx is not None:
            return tdx
    nfb = load_nfb_snapshot(level_scale=level_scale)
    if nfb is not None:
        return nfb
    try:
        return load_snapshot(snapshot_path, level_scale=level_scale)
    except Exception:  # noqa: BLE001
        return mock_congestion(level_scale=level_scale)


class TdxCongestionSource:
    """RoadCongestionSource 實作：NFB 免金鑰優先（快照/即時）→TDX 備援→手製快照→mock。

    （類名沿用；實質已以高公局 NFB 免金鑰開放資料為主，不需 TDX 金鑰。）
    """

    def __init__(self, *, prefer_live: bool = False, snapshot_path: Optional[Path] = None,
                 level_scale: float = 0.25) -> None:
        self._prefer_live = prefer_live
        self._snapshot_path = snapshot_path
        self._k = level_scale

    def load_congestion(self) -> CongestionModel:
        return resolve_congestion(prefer_live=self._prefer_live,
                                  snapshot_path=self._snapshot_path, level_scale=self._k)
