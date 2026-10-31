#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorldPop 台灣網格人口 載入器／下載器（P1 真資料主力；免費、不需帳號、CC BY）。

- 載入：委由 modules.civildefense.adapters.population_grid.load_worldpop_grid（PIL+numpy 讀 GeoTIFF）。
- 下載（可選、非自動）：download_worldpop() 由官方開放 URL 取 1km UN-adjusted 人口計數至唯讀資料夾。
  下載物視為不可信輸入：只讀、不執行、不 import；本腳本以 -I 執行較安全。

來源：https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/2020/TWN/
      twn_ppp_2020_1km_Aggregated_UNadj.tif （EPSG:4326、單波段、約 238KB）。
bundled 檔 sha256：27d000275a0f58379cde451d07a4462bc4ec89d70ce0085374e38b201b1e6e4c
用法：python -I scripts/worldpop_load.py [--download] [--bbox minLng,minLat,maxLng,maxLat] [--aggregate N]
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

PLATFORM_ROOT = Path(__file__).resolve().parents[1]
if str(PLATFORM_ROOT) not in sys.path:
    sys.path.insert(0, str(PLATFORM_ROOT))

WORLDPOP_URL = ("https://data.worldpop.org/GIS/Population/Global_2000_2020_1km_UNadj/"
                "2020/TWN/twn_ppp_2020_1km_Aggregated_UNadj.tif")
DEST = PLATFORM_ROOT / "data" / "civildef" / "worldpop" / "twn_ppp_2020_1km_UNadj.tif"
EXPECT_SHA256 = "27d000275a0f58379cde451d07a4462bc4ec89d70ce0085374e38b201b1e6e4c"


MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024  # 下載大小上限（WorldPop 1km ~238KB；防無界/超大）。


def download_worldpop(url: str = WORLDPOP_URL, dest: Path = DEST, *, timeout: int = 120,
                      expect_sha256: str = EXPECT_SHA256, max_bytes: int = MAX_DOWNLOAD_BYTES) -> str:
    """下載 WorldPop GeoTIFF（非自動；明確呼叫才下載）。fail-closed：

    串流讀取並限大小上限→寫暫存檔→核對 sha256→僅相符才原子搬移覆蓋目標；不符或超限即刪暫存檔並 raise，
    **絕不以未驗證內容覆寫既有良檔**。回 sha256。
    """
    import urllib.request as u
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.sha256()
    total = 0
    try:
        with u.urlopen(url, timeout=timeout) as r, open(tmp, "wb") as f:  # noqa: S310 (官方 https 開放資料)
            while True:
                chunk = r.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("下載超過大小上限 %d bytes（fail-closed）" % max_bytes)
                h.update(chunk)
                f.write(chunk)
        digest = h.hexdigest()
        if expect_sha256 and digest != expect_sha256:
            raise ValueError("下載 sha256 不符（期望 %s 得 %s）；不覆寫既有良檔（fail-closed）"
                             % (expect_sha256, digest))
        tmp.replace(dest)  # 原子搬移（僅驗證通過才覆寫）
        return digest
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _parse_bbox(s: str):
    parts = [float(x) for x in s.split(",")]
    if len(parts) != 4:
        raise ValueError("bbox 需 minLng,minLat,maxLng,maxLat")
    return (parts[0], parts[1], parts[2], parts[3])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--download", action="store_true", help="下載 WorldPop GeoTIFF（非自動）")
    ap.add_argument("--bbox", type=_parse_bbox, default=None, help="minLng,minLat,maxLng,maxLat（預設台北都會）")
    ap.add_argument("--aggregate", type=int, default=2)
    args = ap.parse_args()
    if args.download:
        sha = download_worldpop()
        print("downloaded %s sha256=%s" % (DEST, sha))
        print("sha match:", sha == EXPECT_SHA256)
    from modules.civildefense.adapters.population_grid import TAIPEI_BBOX, load_worldpop_grid
    bbox = args.bbox if args.bbox is not None else TAIPEI_BBOX
    cells = load_worldpop_grid(bbox=bbox, aggregate=args.aggregate)
    print("cells=%d pop_sum=%d bbox=%s aggregate=%d"
          % (len(cells), sum(c.population for c in cells), bbox, args.aggregate))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
