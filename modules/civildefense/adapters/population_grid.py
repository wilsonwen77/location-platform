"""WorldPop/GHSL 網格人口 adapter（P1 真資料主力）：GeoTIFF→標準人口格點（PopCell）。

真資料：WorldPop 1km UN-adjusted 人口計數（EPSG:4326、單波段 float、免費下載不需帳號；CC BY）。
以 PIL 讀 TIFF＋numpy 聚合，GeoTIFF 地理標籤（ModelPixelScale 33550、ModelTiepoint 33922）換算每格經緯度，
無需 gdal/rasterio/pyproj（資料本即經緯度）。去識別：只輸出聚合格點（lat/lng/人數），無真人個資/個體定位。
下載物視為不可信輸入：只讀、不執行、不 import；路徑由呼叫端給定（預設 bundled 小檔）。

現勢度誠實標註：WorldPop 2020 1km 推估人口（非即時頭數）；source 標記隨格點回傳供上層標示。
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from ..domain import PopCell

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
# bundled 真資料（WorldPop 台灣 2020 1km UN-adjusted；~238KB，離線確定性）。
DEFAULT_WORLDPOP_TIF = PLATFORM_ROOT / "data" / "civildef" / "worldpop" / "twn_ppp_2020_1km_UNadj.tif"
_NODATA_SENTINEL = -1e6  # WorldPop nodata 為 -99999；一律丟棄 <=0。

# 台北都會預設 bbox（min_lng,min_lat,max_lng,max_lat）；demo 聚焦可運算範圍。
TAIPEI_BBOX: Tuple[float, float, float, float] = (121.40, 24.90, 121.70, 25.22)


# 讀圖前像素數硬閘（防解壓炸彈/超大檔）。WorldPop 1km 全台約 44 萬像素，遠低於此。
_MAX_PIXELS = 20_000_000
# 聚合前 bbox 內有效（人口>0）像素數上限（防大 bbox 逐像素迴圈/dict 記憶體爆量）。全台約 4.8 萬，遠低於此。
_MAX_MASKED_PIXELS = 2_000_000


def _read_geotiff(path: Path):
    """讀 WorldPop GeoTIFF → (array[H,W] float, X0 左上經度, Y0 左上緯度, sx 經度/格, sy 緯度/格)。

    僅用 PIL＋numpy（無 gdal）。以地理標籤取原點與像素大小；資料為 EPSG:4326，像素即度。
    展開 numpy 前先以 im.size 驗像素數上限（fail-closed，防解壓炸彈）。
    """
    try:
        from PIL import Image
        import numpy as np
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError("WorldPop adapter 需 PIL＋numpy：%s" % exc) from exc
    im = Image.open(path)
    w, h = im.size
    if w * h > _MAX_PIXELS:
        raise ValueError("GeoTIFF 像素數 %d 超過上限 %d（fail-closed，防解壓炸彈）" % (w * h, _MAX_PIXELS))
    tags = im.tag_v2
    ps = tags.get(33550)   # ModelPixelScale (sx, sy, sz)
    tp = tags.get(33922)   # ModelTiepoint (i,j,k, X,Y,Z)
    if not ps or not tp or len(ps) < 2 or len(tp) < 6:
        raise ValueError("非預期 GeoTIFF：缺 ModelPixelScale/ModelTiepoint 地理標籤")
    sx, sy = float(ps[0]), float(ps[1])
    x0, y0 = float(tp[3]), float(tp[4])  # 左上角原點（像素 0,0）
    arr = np.array(im, dtype="float64")
    return arr, x0, y0, sx, sy


def load_worldpop_grid(path: Optional[Path] = None, *,
                       bbox: Optional[Tuple[float, float, float, float]] = TAIPEI_BBOX,
                       aggregate: int = 2) -> List[PopCell]:
    """讀 WorldPop GeoTIFF→聚合人口格點。**先逐像素 bbox 遮罩再聚合**（避免跨界區塊混入框外/漏算框內）。

    每像素以其中心經緯度判斷是否落 bbox；只聚合落 bbox 且人口>0 的像素，依 (像素列//aggregate, 行//aggregate)
    分塊，population 加總、座標取塊內像素的人口加權質心。確定性（塊鍵排序走訪＋穩定 id）。
    回 PopCell[]（id=grid-RRRR-CCCC、lat/lng 質心、population 整數、risk 預設 1.0）。
    """
    import numpy as np
    p = Path(path) if path is not None else DEFAULT_WORLDPOP_TIF
    if not p.exists():
        raise FileNotFoundError("WorldPop 資料不存在：%s" % p)
    if aggregate < 1:
        raise ValueError("aggregate 須 >=1")
    arr, x0, y0, sx, sy = _read_geotiff(p)
    H, W = arr.shape
    # 像素中心經緯度（EPSG:4326；lng 向東增、lat 向南減）。
    lng_c = x0 + (np.arange(W) + 0.5) * sx            # (W,)
    lat_c = y0 - (np.arange(H) + 0.5) * sy            # (H,)
    pop = np.where(arr > 0, arr, 0.0)                 # 丟棄負/nodata(-99999)/0
    mask = pop > 0
    if bbox is not None:
        mnlng, mnlat, mxlng, mxlat = bbox
        col_in = (lng_c >= mnlng) & (lng_c <= mxlng)  # (W,)
        row_in = (lat_c >= mnlat) & (lat_c <= mxlat)  # (H,)
        mask = mask & row_in[:, None] & col_in[None, :]
    rows, cols = np.nonzero(mask)
    if rows.size > _MAX_MASKED_PIXELS:
        raise ValueError("bbox 內有效像素 %d 超過上限 %d（fail-closed；請縮小 bbox 或加大 aggregate）"
                         % (rows.size, _MAX_MASKED_PIXELS))
    # 逐像素累積到聚合塊（人口加權質心）。
    acc: dict = {}
    for i, j in zip(rows.tolist(), cols.tolist()):
        w = float(pop[i, j])
        key = (i // aggregate, j // aggregate)
        a = acc.get(key)
        plng, plat = float(lng_c[j]), float(lat_c[i])
        if a is None:
            acc[key] = [w, plat * w, plng * w]
        else:
            a[0] += w
            a[1] += plat * w
            a[2] += plng * w
    out: List[PopCell] = []
    for (bi, bj) in sorted(acc.keys()):
        wsum, latw, lngw = acc[(bi, bj)]
        if wsum <= 0:
            continue
        out.append(PopCell(id="grid-%04d-%04d" % (bi, bj), lat=round(latw / wsum, 6),
                           lng=round(lngw / wsum, 6), population=int(round(wsum)), risk=1.0))
    return out


class WorldPopPopulationSource:
    """PopulationGridSource 實作：bundled WorldPop 真資料（台灣 2020 1km UN-adjusted）。"""

    source = "worldpop-2020-1km-unadj"

    def __init__(self, path: Optional[Path] = None, *, aggregate: int = 2) -> None:
        self._path = Path(path) if path is not None else DEFAULT_WORLDPOP_TIF
        self._aggregate = aggregate

    def load_population(self, *, bbox: Optional[Tuple[float, float, float, float]] = TAIPEI_BBOX) -> List[PopCell]:
        return load_worldpop_grid(self._path, bbox=bbox, aggregate=self._aggregate)
