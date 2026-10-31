#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-CIVILDEF-DATASOURCES-P1 資料門 adapter 純函式承重（assert-based、exit 0/1）。

taskId: location-platform-civildef-datasources-p1-20261031｜risk: L
frozen intent sha256: 8467e5ac18c84953d7f02f4fb4fcaa1cf5b12a1e5a0e76c5f56ebd3c5d43235f

涵蓋（純民防綠區、去識別、確定性，無武器/targeting）：
 - WorldPop 人口 adapter（真資料）：bundled GeoTIFF→聚合格點、pop>0、確定性、bbox 裁切、aggregate、去 nodata；
   **去識別活證**：輸出只含 id/lat/lng/population/risk，無任何真人個資/個體欄位。
 - 壅塞模型：factor>=1、命中熱點>1、範圍外=1、無熱點=1（旗標 off 位元一致）、確定性/相等。
 - road_congestion：快照讀入(source=snapshot)、mock 確定性、resolve 無金鑰→snapshot、快照缺→mock fallback。
 - domain 壅塞感知：congestion_factor None＝不改動（與無壅塞位元一致，回歸不破）；有壅塞→改變就近排序（負對照）。
 - synthetic_source：與既有 demo 合成人口位元一致（旗標 off 回歸）。
 - 旗標解析：civildef_realdata_enabled 讀 env。
退出碼：全 PASS=0；任一 FAIL=1。
"""
import os
import sys
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.civildefense.domain import PopCell, Shelter, allocate_capacity_aware  # noqa: E402
from modules.civildefense.ports import CongestionModel  # noqa: E402
from modules.civildefense.adapters.population_grid import (  # noqa: E402
    TAIPEI_BBOX, WorldPopPopulationSource, load_worldpop_grid,
)
from modules.civildefense.adapters import road_congestion as rc  # noqa: E402
from modules.civildefense.adapters.synthetic_source import SyntheticPopulationSource  # noqa: E402
from modules.civildefense.application import civildef_realdata_enabled  # noqa: E402

_PASS = 0
_FAIL = 0


def _check(name, cond, detail=""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print("  PASS %s" % name)
    else:
        _FAIL += 1
        print("  FAIL %s %s" % (name, ("- " + detail) if detail else ""))


def test_worldpop_adapter():
    print("[WorldPop 人口 adapter（真資料）]")
    src = WorldPopPopulationSource(aggregate=2)
    cells = src.load_population()  # 台北都會 bbox
    _check("台北格點非空", len(cells) > 100, "n=%d" % len(cells))
    _check("人口合理(>300萬台北都會)", sum(c.population for c in cells) > 3_000_000,
           "pop=%d" % sum(c.population for c in cells))
    _check("來源標註 worldpop", src.source.startswith("worldpop"))
    _check("全為正人口（去 nodata/<=0）", all(c.population > 0 for c in cells))
    _check("座標落台北 bbox", all(121.40 <= c.lng <= 121.70 and 24.90 <= c.lat <= 25.22 for c in cells))
    # 確定性
    _check("確定性（同參數同輸出）",
           [c.__dict__ for c in cells] == [c.__dict__ for c in src.load_population()])
    # 去識別：PopCell 只有 id/lat/lng/population/risk，無個資欄位
    fields = set(PopCell.__dataclass_fields__.keys())
    _check("去識別：欄位僅聚合格點屬性", fields == {"id", "lat", "lng", "population", "risk"}, str(fields))
    # aggregate 更大→格數更少
    coarse = load_worldpop_grid(bbox=TAIPEI_BBOX, aggregate=4)
    _check("aggregate 增→格數減", len(coarse) < len(cells), "coarse=%d fine=%d" % (len(coarse), len(cells)))


def test_congestion_model():
    print("[壅塞模型 factor]")
    empty = CongestionModel()
    _check("無熱點→factor 恆 1.0（旗標 off 位元一致）", empty.factor(25.0, 121.5, 25.1, 121.6) == 1.0)
    m = CongestionModel([{"lat": 25.0, "lng": 121.5, "radius_km": 3.0, "level": 4.0}],
                        level_scale=0.25, source="snapshot")
    _check("命中熱點→factor>1", m.factor(25.0, 121.5, 25.0, 121.5) == 1.0 + 0.25 * 4.0)
    _check("遠離熱點→factor==1", m.factor(40.0, 100.0, 41.0, 101.0) == 1.0)
    _check("factor 恆 >=1", all(m.factor(a, b, a + 0.01, b + 0.01) >= 1.0
                               for a, b in [(25.0, 121.5), (24.0, 120.0)]))
    _check("確定性相等", m == CongestionModel(
        [{"lat": 25.0, "lng": 121.5, "radius_km": 3.0, "level": 4.0}], level_scale=0.25, source="snapshot"))


def test_road_congestion_adapter():
    print("[road_congestion adapter／分級 fallback]")
    snap = rc.load_snapshot()
    _check("快照讀入 source=snapshot", snap.source == "snapshot")
    mock = rc.mock_congestion()
    _check("mock source=mock", mock.source == "mock")
    _check("mock 確定性", mock == rc.mock_congestion())
    # 無金鑰（清掉 env）→ resolve 不走即時、用快照
    saved = {k: os.environ.pop(k, None) for k in ("TDX_CLIENT_ID", "TDX_CLIENT_SECRET")}
    try:
        _check("無金鑰→tdx_credentials_present False", rc.tdx_credentials_present() is False)
        _check("無金鑰→tdx_live_or_none 回 None", rc.tdx_live_or_none() is None)
        resolved = rc.resolve_congestion(prefer_live=True)
        _check("無金鑰 resolve→snapshot（非即時）", resolved.source == "snapshot", resolved.source)
        # 快照缺→mock fallback
        missing = rc.resolve_congestion(prefer_live=True, snapshot_path=PLATFORM_ROOT / "data" / "nope.json")
        _check("快照缺→mock fallback", missing.source == "mock", missing.source)
    finally:
        for k, v in saved.items():
            if v is not None:
                os.environ[k] = v


def test_domain_congestion_aware():
    print("[domain 壅塞感知＋負對照]")
    # 兩避難所：A 近但壓在壅塞熱點、B 較遠但暢通（出熱點半徑）；壅塞應使 AI 改選 B。
    shelters = [Shelter(id="A", lat=25.00, lng=121.50, capacity=100, district="d"),
                Shelter(id="B", lat=25.00, lng=121.55, capacity=100, district="d")]
    cells = [PopCell(id="c", lat=25.00, lng=121.49, population=80)]
    base = allocate_capacity_aware(cells, shelters)  # 無壅塞
    _check("無壅塞 congestion_aware False", base["congestion_aware"] is False)
    # 位元一致：顯式傳 None 與不傳一致
    explicit_none = allocate_capacity_aware(cells, shelters, congestion_factor=None)
    _check("congestion_factor None 位元一致", base == explicit_none)
    base_target = base["assignments"][0][1]
    # 熱點壓在 A 附近小半徑（c→A 中點命中、c→B 中點在半徑外）＋高倍率 → A 有效成本暴增、期望改指派到 B。
    hot = CongestionModel([{"lat": 25.00, "lng": 121.50, "radius_km": 1.0, "level": 5.0}],
                          level_scale=5.0, source="mock")
    congested = allocate_capacity_aware(cells, shelters, congestion_factor=hot.factor)
    _check("壅塞 congestion_aware True", congested["congestion_aware"] is True)
    cong_target = congested["assignments"][0][1]
    _check("壅塞改變就近排序（A→B）", base_target == "A" and cong_target == "B",
           "base=%s cong=%s" % (base_target, cong_target))
    _check("壅塞下容量硬約束仍守", congested["capacity_respected"] is True)
    # 負對照：移除壅塞（factor None）→回退純距離（與 base 同）
    _check("移除壅塞→退回純距離（負對照）",
           allocate_capacity_aware(cells, shelters, congestion_factor=None)["assignments"] == base["assignments"])


def test_congestion_model_validation():
    print("[壅塞模型 驗證＋factor clamp（Codex round1 Minor7）]")
    import math as _m
    ok = True
    try:
        CongestionModel(level_scale=-1.0)
        ok = False
    except ValueError:
        pass
    _check("負 level_scale→ValueError", ok)
    ok = True
    try:
        CongestionModel([{"lat": 25.0, "lng": 121.5, "radius_km": 1.0}])  # 缺 level
        ok = False
    except ValueError:
        pass
    _check("壞熱點（缺 level）→ValueError", ok)
    ok = True
    try:
        CongestionModel([{"lat": 999.0, "lng": 121.5, "radius_km": 1.0, "level": 1.0}])  # 座標超界
        ok = False
    except ValueError:
        pass
    _check("座標超界→ValueError", ok)
    ok = True
    try:
        CongestionModel(level_scale=True)  # bool 偽裝數值
        ok = False
    except ValueError:
        pass
    _check("level_scale=bool→ValueError", ok)
    ok = True
    try:
        CongestionModel(level_scale=1e308)  # 超上限→防 factor inf
        ok = False
    except ValueError:
        pass
    _check("level_scale 超上限(100)→ValueError", ok)
    ok = True
    try:
        CongestionModel([{"lat": True, "lng": 121.5, "radius_km": 1.0, "level": 1.0}])  # bool 座標
        ok = False
    except ValueError:
        pass
    _check("熱點 lat=bool→ValueError", ok)
    m = CongestionModel([{"lat": 25.0, "lng": 121.5, "radius_km": 3.0, "level": 2.0}], level_scale=0.25)
    _check("factor 恆 >=1（命中）", m.factor(25.0, 121.5, 25.0, 121.5) >= 1.0)
    _check("factor 恆 >=1（未命中）", m.factor(0.0, 0.0, 0.1, 0.1) == 1.0)
    # 嚴重度 clamp 至 0..4：level 999 → clamp 4，factor 有限且==1+scale*4。
    big = CongestionModel([{"lat": 25.0, "lng": 121.5, "radius_km": 3.0, "level": 999.0}], level_scale=1.0)
    fv = big.factor(25.0, 121.5, 25.0, 121.5)
    _check("嚴重度 clamp→factor 有限(==1+1*4=5)", fv == 5.0, str(fv))
    _check("captured_at 可攜（現勢度揭露）",
           CongestionModel(source="snapshot", captured_at="2026-10-31T09:00:00+08:00").captured_at
           == "2026-10-31T09:00:00+08:00")


def test_tdx_normalize_severity():
    print("[TDX 正規化 嚴重度映射＋無座標誠實回空（Codex round1 Major1/2）]")
    from scripts.tdx_fetch import _normalize_live
    payload = {"LiveTraffics": [
        {"SectionID": "S1", "CongestionLevel": 1},   # 暢通→嚴重度0→略過
        {"SectionID": "S2", "CongestionLevel": 3},   # 壅塞→嚴重度2
        {"SectionID": "S3", "CongestionLevel": -1},  # 封閉→嚴重度4
        {"SectionID": "S4", "CongestionLevel": 0},   # 無資料→略過
    ]}
    coords = {"S1": (25.0, 121.5), "S2": (25.05, 121.52), "S3": (25.1, 121.55), "S4": (25.0, 121.4)}
    hs = _normalize_live(payload, coords)
    by = {h["segment"]: h["level"] for h in hs}
    _check("暢通(1)不列入(嚴重度0)", "S1" not in by)
    _check("壅塞(3)→嚴重度2", by.get("S2") == 2.0, str(by))
    _check("封閉(-1)→嚴重度4(避走)", by.get("S3") == 4.0, str(by))
    _check("無資料(0)略過", "S4" not in by)
    _check("無路段座標對照→誠實回空（P1 不定位）", _normalize_live(payload, None) == [])


def test_tdx_live_wiring():
    print("[TDX 即時接線 section_coords→可定位（Codex round2 Major1）]")
    coords = rc._load_section_coords()
    _check("路段座標表載入（bundle）", isinstance(coords, dict) and len(coords) >= 4, str(type(coords)))
    from scripts.tdx_fetch import _normalize_live
    # 以 bundle 表的真實 SectionID 構造即時回應→應產出可定位熱點（證明接線通）。
    sids = list(coords.keys())[:2]
    payload = {"LiveTraffics": [{"SectionID": sids[0], "CongestionLevel": 3},
                                {"SectionID": sids[1], "CongestionLevel": 4}]}
    hs = _normalize_live(payload, coords)
    _check("有座標表→即時產出熱點（非空）", len(hs) == 2, str(hs))
    _check("熱點座標取自路段表", hs[0]["lat"] == coords[sids[0]][0])
    # resolve 偏好 live：monkeypatch tdx_live_or_none 回 tdx 模型 → source=tdx 勝過快照。
    orig = rc.tdx_live_or_none
    try:
        rc.tdx_live_or_none = lambda **kw: CongestionModel(  # type: ignore
            [{"lat": 25.0, "lng": 121.5, "radius_km": 2.0, "level": 2.0}], source="tdx")
        resolved = rc.resolve_congestion(prefer_live=True)
        _check("有即時→resolve 用 source=tdx（偏好即時）", resolved.source == "tdx", resolved.source)
    finally:
        rc.tdx_live_or_none = orig


def test_worldpop_bbox_exact():
    print("[WorldPop bbox 精確邊界（Codex round2 M3 回歸）]")
    import numpy as np
    from modules.civildefense.adapters.population_grid import (
        _read_geotiff, DEFAULT_WORLDPOP_TIF, TAIPEI_BBOX, load_worldpop_grid)
    arr, x0, y0, sx, sy = _read_geotiff(DEFAULT_WORLDPOP_TIF)
    H, W = arr.shape
    lng = x0 + (np.arange(W) + 0.5) * sx
    lat = y0 - (np.arange(H) + 0.5) * sy
    pop = np.where(arr > 0, arr, 0.0)
    mnlng, mnlat, mxlng, mxlat = TAIPEI_BBOX
    m = (pop > 0) & ((lat >= mnlat) & (lat <= mxlat))[:, None] & ((lng >= mnlng) & (lng <= mxlng))[None, :]
    truth = round(float(pop[m].sum()))
    cells = load_worldpop_grid(bbox=TAIPEI_BBOX, aggregate=2)
    got = sum(c.population for c in cells)
    _check("聚合總和==精確像素中心和（差<=格數四捨五入）", abs(truth - got) <= len(cells),
           "truth=%d got=%d cells=%d" % (truth, got, len(cells)))


def test_download_failclosed():
    print("[WorldPop 下載 fail-closed（Codex round2 M5 回歸；file:// 無網路）]")
    import tempfile
    from modules.civildefense.adapters import population_grid as pg  # noqa: F401
    from scripts.worldpop_load import download_worldpop
    d = Path(tempfile.mkdtemp())
    src = d / "src.bin"
    src.write_bytes(b"NEWDATA")
    dest = d / "dest.tif"
    dest.write_bytes(b"GOOD-EXISTING")  # 既有良檔
    src_url = src.resolve().as_uri()
    raised = False
    try:
        download_worldpop(url=src_url, dest=dest, expect_sha256="deadbeef" * 8, timeout=10)
    except ValueError:
        raised = True
    _check("sha 不符→raise", raised)
    _check("既有良檔未被覆寫（fail-closed）", dest.read_bytes() == b"GOOD-EXISTING")
    _check("暫存 .part 已清除", not dest.with_suffix(dest.suffix + ".part").exists())


def test_synthetic_source_bit_identical():
    print("[synthetic_source 與既有 demo 位元一致]")
    from scripts.civildef_demo_fixture import load_shelters, synthetic_population
    sh = load_shelters(limit=50)
    direct = synthetic_population(sh, seed=20261031, cells=60)
    viasrc = SyntheticPopulationSource(sh, cells=60, seed=20261031).load_population()
    _check("synthetic_source==fixture（位元一致）",
           [c.__dict__ for c in direct] == [c.__dict__ for c in viasrc])


def test_realdata_flag():
    print("[真資料旗標解析]")
    saved = os.environ.pop("LOC_ENABLE_CIVILDEF_REALDATA", None)
    try:
        _check("未設→off", civildef_realdata_enabled() is False)
        os.environ["LOC_ENABLE_CIVILDEF_REALDATA"] = "1"
        _check("=1→on", civildef_realdata_enabled() is True)
        os.environ["LOC_ENABLE_CIVILDEF_REALDATA"] = "0"
        _check("=0→off", civildef_realdata_enabled() is False)
    finally:
        if saved is not None:
            os.environ["LOC_ENABLE_CIVILDEF_REALDATA"] = saved
        else:
            os.environ.pop("LOC_ENABLE_CIVILDEF_REALDATA", None)


def main():
    print("=== PLATFORM-CIVILDEF-DATASOURCES-P1 資料門承重 ===")
    for t in (test_worldpop_adapter, test_congestion_model, test_congestion_model_validation,
              test_road_congestion_adapter, test_tdx_normalize_severity, test_tdx_live_wiring,
              test_worldpop_bbox_exact, test_download_failclosed,
              test_domain_congestion_aware, test_synthetic_source_bit_identical, test_realdata_flag):
        t()
    print("=== PASS=%d FAIL=%d ===" % (_PASS, _FAIL))
    return 0 if _FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
