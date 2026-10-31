#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDX 國道即時路況抓取（P1 選配；免費金鑰走環境變數）。

分級啟用（規格 23 §二）：需 TDX_CLIENT_ID／TDX_CLIENT_SECRET（免費申請）。**無金鑰→回 []／不抓取**，
civildef 以快照/mock fallback。去識別：只取聚合路段壅塞「等級」，不取車輛/個人資料。金鑰走 env、不硬編。

誠實限制（P1）：TDX 即時國道壅塞資料 `Live/Freeway` 僅含 SectionID＋CongestionLevel，**不含座標**；
要落成可供疏散模型用的地理熱點，需再串「國道路段幾何（Section geometry）」資料集。本 P1 未納該幾何集，
故**即時路徑在無路段座標對照表時回 []**（caller fallback 快照/mock）——此為明列殘留，非靜默失效。
若提供 section_coords（SectionID→(lat,lng)）對照表，_normalize_live 可正確產出熱點（純函式、可測）。

嚴重度正規化：TDX CongestionLevel 1=暢通→嚴重度0(不加權)；2→1；3→2；4→3；5=停滯→4；-1=封閉→4(避走)；0=無資料→略過。
用法：python -I scripts/tdx_fetch.py [--out <snapshot.json>]
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

PLATFORM_ROOT = Path(__file__).resolve().parents[1]
TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDX/protocol/openid-connect/token"
# 國道即時路況（TDX Freeway v2）；回 {"LiveTraffics":[{SectionID,TravelSpeed,CongestionLevel,...}]}（無座標）。
LIVE_FREEWAY_URL = "https://tdx.transportdata.tw/api/basic/v2/Road/Traffic/Live/Freeway?%24format=JSON"
# TDX CongestionLevel → 嚴重度（0=暢通，不加權）。
_SEVERITY = {1: 0.0, 2: 1.0, 3: 2.0, 4: 3.0, 5: 4.0, -1: 4.0}  # 0/其他=無資料→略過


def credentials_present() -> bool:
    return bool(os.environ.get("TDX_CLIENT_ID") and os.environ.get("TDX_CLIENT_SECRET"))


def _get_token() -> str:
    import requests
    cid, sec = os.environ["TDX_CLIENT_ID"], os.environ["TDX_CLIENT_SECRET"]
    r = requests.post(TOKEN_URL, data={"grant_type": "client_credentials",
                                       "client_id": cid, "client_secret": sec}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def _normalize_live(payload: dict,
                    section_coords: Optional[Dict[str, Tuple[float, float]]] = None,
                    *, radius_km: float = 2.0) -> List[dict]:
    """TDX Live/Freeway 回應→壅塞熱點（純函式、可測）。無 section_coords 則無法定位→回 []（誠實）。

    只取有座標對照且嚴重度>0 的路段；回 [{lat,lng,radius_km,level(嚴重度),segment}]。
    """
    rows = payload.get("LiveTraffics") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not section_coords:
        return []
    out: List[dict] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        sid = str(row.get("SectionID", ""))
        lvl = row.get("CongestionLevel")
        sev = _SEVERITY.get(int(lvl)) if isinstance(lvl, (int, float)) else None
        coord = section_coords.get(sid)
        if sev is None or sev <= 0 or coord is None:
            continue
        out.append({"lat": float(coord[0]), "lng": float(coord[1]), "radius_km": radius_km,
                    "level": sev, "segment": sid})
    return out


def fetch_congestion_hotspots(section_coords: Optional[Dict[str, Tuple[float, float]]] = None) -> List[dict]:
    """有金鑰時抓 TDX Live/Freeway→正規化熱點。無金鑰/無路段座標/失敗→回 []（caller fallback，誠實不靜默誤導）。"""
    if not credentials_present():
        return []
    try:
        import requests
        token = _get_token()
        r = requests.get(LIVE_FREEWAY_URL, headers={"authorization": "Bearer " + token}, timeout=30)
        r.raise_for_status()
        return _normalize_live(r.json(), section_coords)
    except Exception:  # noqa: BLE001
        return []


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(PLATFORM_ROOT / "data" / "civildef" / "congestion"
                                        / "taipei_congestion_snapshot.json"))
    args = ap.parse_args()
    if not credentials_present():
        print("TDX 金鑰未設（TDX_CLIENT_ID/SECRET）；跳過抓取，civildef 以既有快照/mock fallback。")
        return 0
    # 與 runtime 共用同一條接線：載入路段座標表傳入（缺表/placeholder→無法定位→回 []）。
    section_coords = None
    try:
        raw = json.loads((PLATFORM_ROOT / "data" / "civildef" / "congestion"
                          / "freeway_section_coords.json").read_text(encoding="utf-8"))
        secs = raw.get("sections") if isinstance(raw, dict) else None
        if isinstance(secs, dict):
            section_coords = {str(k): (float(v[0]), float(v[1])) for k, v in secs.items()
                              if isinstance(v, (list, tuple)) and len(v) == 2}
    except Exception:  # noqa: BLE001
        section_coords = None
    hotspots = fetch_congestion_hotspots(section_coords)
    if not hotspots:
        print("TDX 即時無可定位熱點（需官方國道路段幾何對照表；placeholder 無法匹配官方 SectionID）；保留既有快照。")
        return 0
    import datetime
    out = {"_note": "TDX 國道即時壅塞落快照（去識別、聚合路段嚴重度）。", "source": "tdx",
           "captured_at": datetime.datetime.now().astimezone().isoformat(),
           "crs": "EPSG:4326", "hotspots": hotspots}
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("wrote %d hotspots -> %s" % (len(hotspots), args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
