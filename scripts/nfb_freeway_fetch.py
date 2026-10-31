#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""高公局(NFB) TISVCloud 國道開放資料抓取（**免金鑰**；P1 真即時路況來源）。

重大發現：TDX 國道即時壅塞的底層＝高公局 TISVCloud 免費開放資料（同 MOTC2.0 標準、同 SectionID 空間），
**不需 TDX 金鑰**即可取得：
- SectionShape_0000.xml.gz（每日）：SectionID→Geometry(LINESTRING WGS84 座標)。
- LiveTraffic_HHMM.xml.gz（每 60 秒）：SectionID→CongestionLevel(1..5)、TravelSpeed。
兩者 join → 地理定位的即時國道壅塞熱點，餵民防疏散路網壅塞權重。純公共、去識別（只路段等級/幾何，無車輛/個資）。

下載物安全：只讀、不執行、不 import；串流大小上限；gzip 解壓上限；以 -I 執行較安全。
確定性：離線測試以 bundled 快照（section 座標表＋LiveTraffic 快照）為準，不依賴即時網路。
來源：https://tisvcloud.freeway.gov.tw/history/motc20/Section/<YYYYMMDD>/
用法：python -I scripts/nfb_freeway_fetch.py build-coords   # 由 SectionShape 產真實 section 座標表
      python -I scripts/nfb_freeway_fetch.py snapshot        # 抓一份 LiveTraffic 落快照（供離線測試）
"""
from __future__ import annotations

import gzip
import io
import json
import math
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PLATFORM_ROOT = Path(__file__).resolve().parents[1]
BASE = "https://tisvcloud.freeway.gov.tw/history/motc20/Section"
SECTION_COORDS_OUT = PLATFORM_ROOT / "data" / "civildef" / "congestion" / "freeway_section_coords.json"
LIVE_SNAPSHOT_OUT = PLATFORM_ROOT / "data" / "civildef" / "congestion" / "nfb_livetraffic_snapshot.json"

_MAX_DOWNLOAD = 20 * 1024 * 1024      # 下載壓縮檔上限
_MAX_DECOMPRESS = 80 * 1024 * 1024    # 解壓上限（防 gzip 炸彈；串流逐塊讀、超限即止）
# 高公局 CongestionLevel → 正規化嚴重度（0=暢通）。1=暢通→0；2..5→1..4；-1=道路封閉→4（疏散須避開）。
_SEVERITY = {1: 0.0, 2: 1.0, 3: 2.0, 4: 3.0, 5: 4.0, -1: 4.0}
_NS = "{http://traffic.transportdata.tw/standard/traffic/schema/}"
_EARTH_KM = 6371.0088


def _hav(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r1, r2 = math.radians(lat1), math.radians(lat2)
    dlat, dlng = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(r1) * math.cos(r2) * math.sin(dlng / 2) ** 2
    return 2 * _EARTH_KM * math.asin(min(1.0, math.sqrt(a)))


def _download_gz(url: str, *, timeout: int = 90) -> bytes:
    """下載 gzip 檔並**串流解壓**（下載/解壓上限逐塊檢查、fail-closed，防 gzip 炸彈）。回解壓後 bytes。"""
    import urllib.request as u
    req = u.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with u.urlopen(req, timeout=timeout) as r:  # noqa: S310 官方 https 開放資料
        raw = r.read(_MAX_DOWNLOAD + 1)
    if len(raw) > _MAX_DOWNLOAD:
        raise ValueError("下載超過上限 %d bytes（fail-closed）" % _MAX_DOWNLOAD)
    out = bytearray()
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as gz:
        while True:
            chunk = gz.read(1024 * 1024)
            if not chunk:
                break
            out.extend(chunk)
            if len(out) > _MAX_DECOMPRESS:
                raise ValueError("解壓超過上限 %d bytes（fail-closed）" % _MAX_DECOMPRESS)
    return bytes(out)


def _arc_midpoint(pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    """沿線弧長中點（lng,lat 列表）→ (lng,lat)。非頂點索引中點，避免長段偏移。確定性。"""
    if len(pts) == 1:
        return pts[0]
    seg = []
    total = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        d = _hav(y1, x1, y2, x2)
        seg.append(d)
        total += d
    if total <= 0:
        return pts[len(pts) // 2]
    half = total / 2.0
    acc = 0.0
    for i, d in enumerate(seg):
        if acc + d >= half:
            frac = (half - acc) / d if d > 0 else 0.0
            (x1, y1), (x2, y2) = pts[i], pts[i + 1]
            return (x1 + (x2 - x1) * frac, y1 + (y2 - y1) * frac)
        acc += d
    return pts[-1]


def parse_section_shapes(xml_text: str) -> Dict[str, Tuple[float, float]]:
    """SectionShape XML → {SectionID: (lat,lng)}（取 LINESTRING 中點頂點為代表座標）。純函式。"""
    out: Dict[str, Tuple[float, float]] = {}
    for m in re.finditer(r"<SectionShape>(.*?)</SectionShape>", xml_text, re.DOTALL):
        block = m.group(1)
        sid = re.search(r"<SectionID>([^<]+)</SectionID>", block)
        geo = re.search(r"LINESTRING\s*\(([^)]+)\)", block)
        if not sid or not geo:
            continue
        pts = []
        for pair in geo.group(1).split(","):
            xy = pair.strip().split()
            if len(xy) >= 2:
                try:
                    pts.append((float(xy[0]), float(xy[1])))  # lng, lat
                except ValueError:
                    continue
        if not pts:
            continue
        lng, lat = _arc_midpoint(pts)  # 弧長中點代表座標（確定性，避免長段偏移）
        out[sid.group(1).strip()] = (round(lat, 6), round(lng, 6))
    return out


def parse_live_traffic(xml_text: str) -> List[dict]:
    """LiveTraffic XML → [{SectionID, CongestionLevel}]（只取聚合路段等級，去識別）。純函式。"""
    out: List[dict] = []
    for m in re.finditer(r"<LiveTraffic>(.*?)</LiveTraffic>", xml_text, re.DOTALL):
        block = m.group(1)
        sid = re.search(r"<SectionID>([^<]+)</SectionID>", block)
        lvl = re.search(r"<CongestionLevel>([^<]+)</CongestionLevel>", block)
        if not sid or not lvl:
            continue
        try:
            out.append({"SectionID": sid.group(1).strip(), "CongestionLevel": int(lvl.group(1).strip())})
        except ValueError:
            continue
    return out


def build_hotspots(section_coords: Dict[str, Tuple[float, float]], live: List[dict],
                   *, radius_km: float = 2.0) -> List[dict]:
    """join 路段座標＋即時等級 → 壅塞熱點（只保留可定位且嚴重度>0；確定性排序 by SectionID）。"""
    out: List[dict] = []
    for row in sorted(live, key=lambda r: str(r.get("SectionID"))):
        sid = str(row.get("SectionID"))
        sev = _SEVERITY.get(int(row.get("CongestionLevel", 0)))
        coord = section_coords.get(sid)
        if sev is None or sev <= 0 or coord is None:
            continue
        out.append({"lat": coord[0], "lng": coord[1], "radius_km": radius_km,
                    "level": sev, "segment": sid})
    return out


def _latest_live_url(date: Optional[str] = None) -> str:
    """最近一份 LiveTraffic URL。日期與時間同取自回退後時刻（避免午夜前兩分鐘日期錯置）。"""
    import datetime
    t = datetime.datetime.now() - datetime.timedelta(minutes=2)
    d = date or t.strftime("%Y%m%d")  # date 給定則尊重；否則與 hhmm 同回退時刻
    return "%s/%s/LiveTraffic_%s.xml.gz" % (BASE, d, t.strftime("%H%M"))


def fetch_section_coords(date: Optional[str] = None) -> Dict[str, Tuple[float, float]]:
    import datetime
    d = date or datetime.datetime.now().strftime("%Y%m%d")
    xml = _download_gz("%s/%s/SectionShape_0000.xml.gz" % (BASE, d)).decode("utf-8", "replace")
    return parse_section_shapes(xml)


def fetch_live(date: Optional[str] = None) -> List[dict]:
    # date=None → URL 的日期與時間同取自回退後時刻（午夜邊界一致）。
    xml = _download_gz(_latest_live_url(date)).decode("utf-8", "replace")
    return parse_live_traffic(xml)


def main() -> int:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "build-coords"
    import datetime
    if cmd == "build-coords":
        coords = fetch_section_coords()
        out = {"_note": "高公局(NFB) TISVCloud SectionShape 真實國道路段代表座標（LINESTRING 中點），免金鑰公共開放資料、非個資。",
               "source": "nfb-tisvcloud-sectionshape", "crs": "EPSG:4326",
               "built_at": datetime.datetime.now().astimezone().isoformat(),
               "sections": {k: [v[0], v[1]] for k, v in sorted(coords.items())}}
        SECTION_COORDS_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print("wrote %d sections -> %s" % (len(coords), SECTION_COORDS_OUT))
    elif cmd == "snapshot":
        live = fetch_live()
        out = {"_note": "高公局(NFB) LiveTraffic 即時壅塞快照（SectionID+CongestionLevel，去識別），供離線確定性測試。",
               "source": "nfb-tisvcloud-livetraffic", "captured_at": datetime.datetime.now().astimezone().isoformat(),
               "live": live}
        LIVE_SNAPSHOT_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        print("wrote %d live rows -> %s" % (len(live), LIVE_SNAPSHOT_OUT))
    else:
        print("usage: nfb_freeway_fetch.py [build-coords|snapshot]", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
