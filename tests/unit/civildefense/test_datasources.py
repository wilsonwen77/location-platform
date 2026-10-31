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
    print("[road_congestion adapter／NFB 免金鑰為主＋分級 fallback（離線安全）]")
    # 預設（prefer_live=False、離線）→ NFB bundled 真快照（零金鑰、不觸網路）。
    default = rc.resolve_congestion()
    _check("預設 resolve→nfb-snapshot（NFB 真快照、零金鑰）", default.source == "nfb-snapshot", default.source)
    nfb = rc.load_nfb_snapshot()
    _check("NFB 快照讀入 source=nfb-snapshot＋captured_at", nfb is not None and nfb.source == "nfb-snapshot"
           and nfb.captured_at is not None)
    coords = rc._load_section_coords()
    _check("NFB 真路段座標表（數百段）", isinstance(coords, dict) and len(coords) > 100, str(len(coords or {})))
    mock = rc.mock_congestion()
    _check("mock source=mock＋確定性", mock.source == "mock" and mock == rc.mock_congestion())
    # 無 TDX 金鑰＝正常（NFB 免金鑰已足）；且預設不觸網路。
    saved = {k: os.environ.pop(k, None) for k in ("TDX_CLIENT_ID", "TDX_CLIENT_SECRET")}
    try:
        _check("無 TDX 金鑰→credentials_present False", rc.tdx_credentials_present() is False)
        _check("無 TDX 金鑰→tdx_live_or_none None", rc.tdx_live_or_none() is None)
        # NFB 快照＋taipei 快照皆缺（且不 prefer_live）→ mock fallback。
        orig_nfb = rc.load_nfb_snapshot
        try:
            rc.load_nfb_snapshot = lambda **kw: None  # type: ignore
            missing = rc.resolve_congestion(snapshot_path=PLATFORM_ROOT / "data" / "nope.json")
            _check("NFB+taipei 快照皆缺→mock fallback", missing.source == "mock", missing.source)
        finally:
            rc.load_nfb_snapshot = orig_nfb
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


def test_nfb_live_wiring():
    print("[NFB 免金鑰即時接線 SectionShape＋LiveTraffic join（勘查成果）]")
    from scripts.nfb_freeway_fetch import parse_section_shapes, parse_live_traffic, build_hotspots
    # 以 MOTC2.0 標準 XML 片段驗純函式解析＋join（離線、不觸網路）。
    shape_xml = ('<SectionShape><SectionID>0001</SectionID>'
                 '<Geometry>LINESTRING(121.70 25.10,121.73 25.12,121.76 25.14)</Geometry></SectionShape>'
                 '<SectionShape><SectionID>0003</SectionID>'
                 '<Geometry>LINESTRING(121.50 25.05,121.52 25.06)</Geometry></SectionShape>')
    coords = parse_section_shapes(shape_xml)
    c0001 = coords.get("0001")
    _check("SectionShape 解析（SectionID→弧長中點座標）",
           c0001 is not None and abs(c0001[0] - 25.12) < 1e-3 and abs(c0001[1] - 121.73) < 1e-3, str(c0001))
    live_xml = ('<LiveTraffic><SectionID>0001</SectionID><CongestionLevel>1</CongestionLevel></LiveTraffic>'
                '<LiveTraffic><SectionID>0003</SectionID><CongestionLevel>4</CongestionLevel></LiveTraffic>')
    live = parse_live_traffic(live_xml)
    _check("LiveTraffic 解析（SectionID+等級）", len(live) == 2 and live[0]["CongestionLevel"] == 1)
    hs = build_hotspots(coords, live)
    # 0001 等級1=暢通→嚴重度0→略過；0003 等級4→嚴重度3→保留。
    _check("join：暢通(1)略過、壅塞(4)→嚴重度3 保留", len(hs) == 1 and hs[0]["segment"] == "0003"
           and hs[0]["level"] == 3.0, str(hs))
    _check("熱點座標取自 SectionShape", hs[0]["lat"] == coords["0003"][0])
    # resolve 偏好 live：monkeypatch nfb_live_or_none 回 nfb-live 模型 → 勝過快照（不觸網路）。
    orig = rc.nfb_live_or_none
    try:
        rc.nfb_live_or_none = lambda **kw: CongestionModel(  # type: ignore
            [{"lat": 25.0, "lng": 121.5, "radius_km": 2.0, "level": 2.0}], source="nfb-live")
        resolved = rc.resolve_congestion(prefer_live=True)
        _check("prefer_live→resolve 用 source=nfb-live（免金鑰即時優先）", resolved.source == "nfb-live", resolved.source)
    finally:
        rc.nfb_live_or_none = orig


def test_nfb_fixes_regression():
    print("[NFB 修補回歸（Codex NFB 輪 M1-M4）]")
    from scripts.nfb_freeway_fetch import (_SEVERITY, _arc_midpoint, _download_gz, build_hotspots,
                                           parse_section_shapes)
    import scripts.nfb_freeway_fetch as nfb
    # M1：道路封閉 -1→嚴重度 4（疏散須避開），不得被當暢通略過。
    _check("CongestionLevel -1→嚴重度 4", _SEVERITY.get(-1) == 4.0)
    hs = build_hotspots({"S1": (25.0, 121.5)}, [{"SectionID": "S1", "CongestionLevel": -1}])
    _check("封閉路段→產生熱點(嚴重度4)", len(hs) == 1 and hs[0]["level"] == 4.0, str(hs))
    # M2：弧長中點（非頂點索引中點）。長末段情境：索引中點會偏前，弧長中點落長段中央。
    pts = [(121.50, 25.00), (121.501, 25.00), (121.502, 25.00), (121.60, 25.00)]
    amid = _arc_midpoint(pts)
    _check("弧長中點落長段中央(~121.55)", abs(amid[0] - 121.55) < 0.01, str(amid))
    sx = ('<SectionShape><SectionID>L</SectionID>'
          '<Geometry>LINESTRING(121.50 25.00,121.501 25.00,121.502 25.00,121.60 25.00)</Geometry></SectionShape>')
    _check("SectionShape 用弧長中點", abs(parse_section_shapes(sx)["L"][1] - 121.55) < 0.01)
    # M3：gzip 串流解壓上限 fail-closed（file:// 無網路；暫調低上限）。
    import gzip
    import tempfile
    d = Path(tempfile.mkdtemp())
    gzp = d / "big.gz"
    with gzip.open(gzp, "wb") as f:
        f.write(b"X" * 200000)
    saved_lim = nfb._MAX_DECOMPRESS
    raised = False
    try:
        nfb._MAX_DECOMPRESS = 1000  # 解壓上限 1000 bytes < 200000
        try:
            nfb._download_gz(gzp.resolve().as_uri(), timeout=10)
        except ValueError:
            raised = True
    finally:
        nfb._MAX_DECOMPRESS = saved_lim
    _check("gzip 解壓超限→raise（串流 fail-closed）", raised)
    # M4：壞 NFB 快照（壞等級）→ load_nfb_snapshot 降級回 None（不拋、API 可 fallback）。
    bad = d / "bad_live.json"
    bad.write_text('{"live":[{"SectionID":"0001","CongestionLevel":"bad"}]}', encoding="utf-8")
    got = rc.load_nfb_snapshot(live_path=bad)
    _check("壞快照(壞等級)→load_nfb_snapshot 回 None（降級、不拋）", got is None, str(got))
    # M4b（Codex round2/3）：壞『座標』逐項容錯（含字串/超大值/NaN/Inf/越界），好的保留、不整體拋。
    coords_bad = d / "coords_bad.json"
    coords_bad.write_text('{"sections":{"S1":["bad","x"],"OVF":["9e999","1"],"NAN":["NaN","1"],'
                          '"OOB":[999,500],"S2":[25.0,121.5]}}', encoding="utf-8")
    sc = rc._load_section_coords(coords_bad)
    _check("壞座標(字串/超大/NaN/越界)逐項跳過、只保留好的 S2", sc == {"S2": (25.0, 121.5)}, str(sc))
    # 混合好壞座標走完整 load_nfb_snapshot：S2 有即時→仍產出熱點（好的不被壞的拖垮）。
    live_s2 = d / "live_s2.json"
    live_s2.write_text('{"live":[{"SectionID":"S2","CongestionLevel":3}],"captured_at":"2026-10-31T12:00:00+08:00"}',
                       encoding="utf-8")
    mixed = rc.load_nfb_snapshot(live_path=live_s2, coords_path=coords_bad)
    _check("混合好壞座標→S2 仍產熱點(nfb-snapshot)", mixed is not None and mixed.source == "nfb-snapshot"
           and mixed.factor(25.0, 121.5, 25.0, 121.5) > 1.0, str(mixed))
    coords_allbad = d / "coords_allbad.json"
    coords_allbad.write_text('{"sections":{"S1":["bad","x"]}}', encoding="utf-8")
    allbad = rc.load_nfb_snapshot(live_path=bad, coords_path=coords_allbad)
    _check("全壞座標→load_nfb_snapshot 回 None（降級）", allbad is None, str(allbad))
    # Minor（Codex round2/3）：午夜 URL 日期＋HHMM 同取自回退後時刻（固定時鐘斷言）。
    import datetime as _dt
    class _FrozenDT(_dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2027, 1, 1, 0, 0, 30)  # 午夜後 30 秒
    saved_dt = _dt.datetime
    try:
        _dt.datetime = _FrozenDT  # type: ignore  _latest_live_url 內 import datetime → 取模組層名
        url = nfb._latest_live_url()
        _check("午夜後30秒→URL 日期回退至前日 20261231", "/20261231/" in url, url[-45:])
        _check("午夜後30秒→URL 時間回退至 2358", "LiveTraffic_2358" in url, url[-45:])
    finally:
        _dt.datetime = saved_dt  # type: ignore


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
              test_road_congestion_adapter, test_tdx_normalize_severity, test_nfb_live_wiring,
              test_nfb_fixes_regression, test_worldpop_bbox_exact, test_download_failclosed,
              test_domain_congestion_aware, test_synthetic_source_bit_identical, test_realdata_flag):
        t()
    print("=== PASS=%d FAIL=%d ===" % (_PASS, _FAIL))
    return 0 if _FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
