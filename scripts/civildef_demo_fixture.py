"""PLATFORM-CIVILDEF-EVAC-DEMO 合成 fixture：讀既有開放資料避難所 geojson＋產確定性合成人口/威脅。

純 demo：合成人口格點（非真人、非個資）；避難所取 apps/web-console/public/data/taipei-shelters.geojson（政府開放資料）。
確定性：固定 seed＋固定格點規則 → 相同輸出。無 I/O 副作用（只讀 geojson）。
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional

from modules.civildefense.domain import PopCell, Shelter

PLATFORM_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SHELTER_GEOJSON = PLATFORM_ROOT / "apps" / "web-console" / "public" / "data" / "taipei-shelters.geojson"


def load_shelters(path: Optional[Path] = None, *, limit: Optional[int] = None) -> List[Shelter]:
    """讀避難所 geojson → Shelter[]（跳過無 capacity/座標者）。確定性（依檔序，可 limit）。"""
    p = path or DEFAULT_SHELTER_GEOJSON
    fc = json.loads(Path(p).read_text(encoding="utf-8"))
    out: List[Shelter] = []
    for i, feat in enumerate(fc.get("features", [])):
        geom = feat.get("geometry") or {}
        props = feat.get("properties") or {}
        coords = geom.get("coordinates") or []
        cap = props.get("capacity")
        if geom.get("type") != "Point" or len(coords) != 2 or cap is None:
            continue
        out.append(Shelter(id="shelter-%05d" % i, lng=float(coords[0]), lat=float(coords[1]),
                           capacity=int(cap), district=str(props.get("district", ""))))
        if limit is not None and len(out) >= limit:
            break
    return out


def _lcg(seed: int):
    """確定性偽隨機（線性同餘；不依賴 random 全域狀態，跨機一致）。"""
    state = seed & 0xFFFFFFFF
    while True:
        state = (1103515245 * state + 12345) & 0x7FFFFFFF
        yield state / 0x7FFFFFFF


def synthetic_population(shelters: List[Shelter], *, seed: int = 20261031, cells: int = 60,
                         people_min: int = 50, people_max: int = 1200) -> List[PopCell]:
    """以避難所 bbox 為界，產確定性合成人口格點（非真人）。回 PopCell[]（含 risk 權重）。"""
    if not shelters:
        return []
    lats = [s.lat for s in shelters]
    lngs = [s.lng for s in shelters]
    lat0, lat1 = min(lats), max(lats)
    lng0, lng1 = min(lngs), max(lngs)
    rng = _lcg(seed)
    out: List[PopCell] = []
    for i in range(cells):
        la = lat0 + (lat1 - lat0) * next(rng)
        lo = lng0 + (lng1 - lng0) * next(rng)
        pop = people_min + int((people_max - people_min) * next(rng))
        risk = round(0.5 + 1.5 * next(rng), 3)  # 0.5..2.0
        out.append(PopCell(id="cell-%04d" % i, lat=round(la, 6), lng=round(lo, 6), population=pop, risk=risk))
    return out


def centroid_threat(shelters: List[Shelter], *, radius_km: float = 3.0) -> Dict:
    """以避難所質心為威脅影響圓心（demo 威脅範圍）。確定性。"""
    n = len(shelters)
    lat = sum(s.lat for s in shelters) / n
    lng = sum(s.lng for s in shelters) / n
    return {"lat": round(lat, 6), "lng": round(lng, 6), "radius_km": radius_km}
