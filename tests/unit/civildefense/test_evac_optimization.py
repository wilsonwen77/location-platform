#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PLATFORM-CIVILDEF-EVAC-DEMO 民防疏散最佳化 domain 純函式承重（無 DB、assert-based、exit 0/1）。

taskId: location-platform-civildef-evac-demo-20261031｜risk: L
frozen intent sha256: 4b20934771f5e43473672b5de1930feb433e2f2cfede995dad2f45d4f141620f

涵蓋（確定性、去敏、純民防綠區，無武器/targeting）：
 - ALLOW：AI 容量感知分配尊重容量硬約束（overcrowding==0）、就近成本、滿則溢次近（負載分散）。
 - 對比活證：naive 就近全塞忽略容量→超載(overcrowding)；AI 同輸入→0 超載，誠實量化 overcrowding_avoided>0。
   超載(overcrowding)與未安置(unplaced)為不同量綱、不相減（Codex Major4 修補）。
 - MUTATION／負對照：刻意「放寬容量約束」的突變分配器必須退化成超載（證明硬約束承重）。
 - 回歸（Codex 退修）：重複 cell/shelter id 一律拒（Major3）、零容量 shelter 不污染均衡指標（Major5）、
   零加權需求時配備回空陣列而有需求時和==budget（Major6）、impact 壞型別/負半徑→ValidationError（Major1）。
 - 防空容量缺口、救難配備預置（最大餘數、確定性）、威脅影響範圍圓濾、haversine、DENY 驗證。
退出碼：全 PASS=0；任一 FAIL=1（fail-closed）。
"""
import sys
from pathlib import Path

for _s in ("stdout", "stderr"):
    try:
        getattr(sys, _s).reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

PLATFORM_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PLATFORM_ROOT))

from modules.civildefense.domain import (  # noqa: E402
    PopCell, Shelter, ValidationError, allocate_capacity_aware, allocate_naive_nearest,
    capacity_gap, compare_ai_vs_naive, haversine_km, supply_prepositioning, validate_impact,
)
from modules.civildefense.application import build_evac_plan  # noqa: E402

_PASS = 0
_FAIL = 0


def _check(name: str, cond: bool, detail: str = "") -> None:
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print("  PASS %s" % name)
    else:
        _FAIL += 1
        print("  FAIL %s %s" % (name, ("- " + detail) if detail else ""))


def _expect_raises(name: str, fn) -> None:
    global _PASS, _FAIL
    try:
        fn()
    except ValidationError:
        _PASS += 1
        print("  PASS %s (raised ValidationError)" % name)
    except Exception as exc:  # noqa: BLE001
        _FAIL += 1
        print("  FAIL %s - 非預期例外 %r" % (name, exc))
    else:
        _FAIL += 1
        print("  FAIL %s - 未擲出 ValidationError" % name)


# --- 固定小情境（容量偏緊，可觀察分散與超載差異）---------------------------------
def _scenario():
    # 兩座避難所：A 在 (0,0) cap 100；B 在 (0,0.1) cap 100。
    shelters = [
        Shelter(id="A", lat=0.0, lng=0.0, capacity=100, district="d1"),
        Shelter(id="B", lat=0.0, lng=0.1, capacity=100, district="d2"),
    ]
    # 兩個人口區都最靠近 A：c1 150 人、c2 40 人。總需求 190，總容量 200（足夠但需分散）。
    cells = [
        PopCell(id="c1", lat=0.0, lng=0.001, population=150, risk=2.0),
        PopCell(id="c2", lat=0.0, lng=0.002, population=40, risk=1.0),
    ]
    return cells, shelters


def test_haversine():
    print("[haversine 已知距離]")
    d = haversine_km(0.0, 0.0, 0.0, 1.0)
    _check("赤道經度1度≈111.3km", abs(d - 111.32) < 0.5, "got %.4f" % d)
    _check("同點距離0", haversine_km(25.0, 121.5, 25.0, 121.5) == 0.0)


def test_allow_capacity_hard_constraint():
    print("[ALLOW AI 容量硬約束＋負載分散]")
    cells, shelters = _scenario()
    ai = allocate_capacity_aware(cells, shelters)
    assigned = ai["assigned_total"]
    _check("A 不超載(==100)", assigned["A"] == 100, "A=%d" % assigned["A"])
    _check("B 不超載", assigned["B"] <= 100, "B=%d" % assigned["B"])
    _check("總指派==總需求(容量足)", sum(assigned.values()) == 190, str(assigned))
    _check("capacity_respected True", ai["capacity_respected"] is True)
    _check("overcrowding_total==0", ai["overcrowding_total"] == 0)
    _check("unplaced_total==0(容量足)", ai["unplaced_total"] == 0, str(ai["per_cell_unplaced"]))
    _check("B 承接溢出==90", assigned["B"] == 90, "B=%d" % assigned["B"])


def test_naive_vs_ai_quantified():
    print("[對比活證 naive 就近全塞 vs AI 最佳化]")
    cells, shelters = _scenario()
    ai = allocate_capacity_aware(cells, shelters)
    naive = allocate_naive_nearest(cells, shelters)
    cmp = compare_ai_vs_naive(ai, naive)
    _check("naive A 全塞(忽略容量)==190", naive["assigned_total"]["A"] == 190, str(naive["assigned_total"]))
    _check("naive overcrowding_total==90", naive["overcrowding_total"] == 90, str(naive["overcrowding_total"]))
    _check("naive capacity_respected False", naive["capacity_respected"] is False)
    _check("naive unplaced==0(硬塞)", naive["unplaced_total"] == 0)
    _check("AI overcrowding==0", ai["overcrowding_total"] == 0)
    _check("overcrowding_avoided==90(同量綱相減)", cmp["overcrowding_avoided"] == 90,
           str(cmp["overcrowding_avoided"]))
    _check("util 均衡改善(AI<=naive)", cmp["util_balance_improved"] is True,
           "ai_sd=%s nv_sd=%s" % (cmp["ai_util_stddev"], cmp["naive_util_stddev"]))
    _check("AI 尊重容量、naive 不", cmp["ai_capacity_respected"] and not cmp["naive_capacity_respected"])


def test_mutation_relax_constraint_degrades():
    print("[MUTATION/負對照 放寬容量約束→必退化超載]")
    cells, shelters = _scenario()

    def _mutant_ignore_capacity(cells, shelters):
        assigned = {s.id: 0 for s in shelters}
        for c in cells:
            nearest = min(shelters, key=lambda s: (haversine_km(c.lat, c.lng, s.lat, s.lng), s.id))
            assigned[nearest.id] += c.population
        overflow = sum(max(0, assigned[s.id] - s.capacity) for s in shelters)
        return assigned, overflow

    _mut_assigned, mut_overflow = _mutant_ignore_capacity(cells, shelters)
    real = allocate_capacity_aware(cells, shelters)
    _check("突變(無約束)確實超載>0", mut_overflow > 0, "mut_overflow=%d" % mut_overflow)
    _check("真實(有約束)不超載", real["overcrowding_total"] == 0 and real["capacity_respected"] is True)
    _check("兩者行為相異(約束承重)", mut_overflow != real["overcrowding_total"])
    # capacity=0 的避難所，AI 絕不超塞（寧可記 unplaced 也不違約束）。
    zero_cap = [Shelter(id="Z", lat=0.0, lng=0.0, capacity=0, district="d")]
    ai0 = allocate_capacity_aware([PopCell(id="c", lat=0.0, lng=0.0, population=10)], zero_cap)
    _check("cap0 不違約束", ai0["capacity_respected"] is True and ai0["assigned_total"]["Z"] == 0)
    _check("cap0 記 unplaced==需求", ai0["unplaced_total"] == 10, str(ai0["unplaced_total"]))


def test_regression_duplicate_ids():
    print("[回歸 Major3 重複 id 一律拒（避免覆蓋容量/謊報安置）]")
    ok_cell = [PopCell(id="c", lat=0.0, lng=0.0, population=10)]
    dup_shelters = [Shelter(id="X", lat=0.0, lng=0.0, capacity=1, district="d"),
                    Shelter(id="X", lat=0.0, lng=0.001, capacity=100, district="d")]
    _expect_raises("重複 shelter id", lambda: allocate_capacity_aware(ok_cell, dup_shelters))
    dup_cells = [PopCell(id="c", lat=0.0, lng=0.0, population=10),
                 PopCell(id="c", lat=0.0, lng=0.0, population=10)]
    one_shelter = [Shelter(id="A", lat=0.0, lng=0.0, capacity=5, district="d")]
    _expect_raises("重複 cell id", lambda: allocate_capacity_aware(dup_cells, one_shelter))
    _expect_raises("重複 id（naive 亦拒）", lambda: allocate_naive_nearest(ok_cell, dup_shelters))


def test_regression_zero_capacity_balance():
    print("[回歸 Major5 零容量 shelter 不污染均衡指標]")
    # 最近 shelter 容量 0、遠處容量 100；需求 50。naive 把 50 塞進 cap0→超載 50；AI 放遠處→不超載。
    shelters = [
        Shelter(id="near", lat=0.0, lng=0.0, capacity=0, district="d"),
        Shelter(id="far", lat=0.0, lng=0.5, capacity=100, district="d"),
    ]
    cells = [PopCell(id="c", lat=0.0, lng=0.0, population=50)]
    ai = allocate_capacity_aware(cells, shelters)
    naive = allocate_naive_nearest(cells, shelters)
    cmp = compare_ai_vs_naive(ai, naive)
    _check("naive 超載 50（塞進 cap0）", naive["overcrowding_total"] == 50, str(naive["overcrowding_total"]))
    _check("AI 不超載、全安置於 far", ai["capacity_respected"] and ai["assigned_total"]["far"] == 50)
    _check("overcrowding_avoided==50", cmp["overcrowding_avoided"] == 50)
    # 均衡指標只取容量>0 shelter → 不再被 cap0 誤導成「naive 完美均衡」。
    _check("naive 不因 cap0 假裝均衡（仍判 AI 未更差）", cmp["util_balance_improved"] is True,
           "ai_sd=%s nv_sd=%s" % (cmp["ai_util_stddev"], cmp["naive_util_stddev"]))
    _check("naive capacity_respected False", cmp["naive_capacity_respected"] is False)
    # 全 cap0（無任何可定義利用率的 shelter）→ 均衡不可判定，須誠實回 None、不謊稱改善（Codex round2 Major5）。
    all_zero = [Shelter(id="a", lat=0.0, lng=0.0, capacity=0, district="d"),
                Shelter(id="b", lat=0.0, lng=0.001, capacity=0, district="d")]
    one_cell = [PopCell(id="c", lat=0.0, lng=0.0, population=10)]
    cz = compare_ai_vs_naive(allocate_capacity_aware(one_cell, all_zero),
                             allocate_naive_nearest(one_cell, all_zero))
    _check("全 cap0 均衡不可判定 comparable False", cz["util_balance_comparable"] is False)
    _check("全 cap0 util_balance_improved 回 None（不假綠）", cz["util_balance_improved"] is None,
           str(cz["util_balance_improved"]))


def test_capacity_gap():
    print("[防空容量缺口]")
    cells, shelters = _scenario()
    gap = capacity_gap(cells, shelters)
    _check("demand==190", gap["demand"] == 190)
    _check("capacity==200", gap["capacity"] == 200)
    _check("gap==0", gap["gap"] == 0)
    _check("surplus==10", gap["surplus"] == 10)
    big = [PopCell(id="c", lat=0.0, lng=0.0, population=500)]
    gap2 = capacity_gap(big, shelters)
    _check("gap==300(需求>容量)", gap2["gap"] == 300, str(gap2["gap"]))
    _check("by_district 排序", list(gap["capacity_by_district"].keys()) == ["d1", "d2"])


def test_supply_prepositioning():
    print("[救難配備預置 最大餘數法＋零權重契約]")
    cells, shelters = _scenario()
    supply = supply_prepositioning(cells, shelters, budget_points=7)
    _check("有需求時 units 和==budget(無漂移)", sum(x["units"] for x in supply) == 7, str(supply))
    _check("皆非負 units", all(x["units"] >= 0 for x in supply))
    by_id = {x["shelter_id"]: x for x in supply}
    _check("A 權重>B", by_id["A"]["weight"] > by_id.get("B", {"weight": 0.0})["weight"])
    supply2 = supply_prepositioning(cells, shelters, budget_points=7)
    _check("確定性", supply == supply2)
    # Major6 回歸：零加權需求（risk 全 0）→ 空陣列（和 0，無處可預置）。
    zero_risk = [PopCell(id="c", lat=0.0, lng=0.0, population=100, risk=0.0)]
    _check("零加權需求→空陣列", supply_prepositioning(zero_risk, shelters, budget_points=7) == [])


def test_regression_impact_validation():
    print("[回歸 Major1 impact 驗證]")
    _expect_raises("impact lat 非數值", lambda: validate_impact({"lat": "x", "lng": 0.0, "radius_km": 1.0}))
    _expect_raises("impact 負半徑", lambda: validate_impact({"lat": 0.0, "lng": 0.0, "radius_km": -1.0}))
    _expect_raises("impact 缺欄位", lambda: validate_impact({"lat": 0.0}))
    _expect_raises("impact 座標超界", lambda: validate_impact({"lat": 91.0, "lng": 0.0, "radius_km": 1.0}))
    _expect_raises("impact 非有限(inf)", lambda: validate_impact({"lat": float("inf"), "lng": 0.0, "radius_km": 1.0}))
    validate_impact(None)  # None 合法
    _check("impact None 合法（不擲出）", True)
    # build_evac_plan 應將壞 impact 轉成 ValidationError（而非未捕捉 500）。
    cells, shelters = _scenario()
    _expect_raises("build_evac_plan 壞 impact", lambda: build_evac_plan(
        cells, shelters, impact={"lat": "x", "lng": 0.0, "radius_km": 1.0}, supply_budget=5))


def test_impact_filter():
    print("[威脅影響範圍 圓濾]")
    shelters = [Shelter(id="A", lat=0.0, lng=0.0, capacity=1000, district="d")]
    cells = [
        PopCell(id="near", lat=0.0, lng=0.0, population=100),
        PopCell(id="far", lat=10.0, lng=10.0, population=999),
    ]
    impact = {"lat": 0.0, "lng": 0.0, "radius_km": 5.0}
    gap = capacity_gap(cells, shelters, impact=impact)
    _check("僅納入範圍內需求", gap["demand"] == 100, str(gap["demand"]))


def test_deny_validation():
    print("[DENY 輸入驗證]")
    ok_cells = [PopCell(id="c", lat=0.0, lng=0.0, population=10)]
    _expect_raises("空 shelters", lambda: allocate_capacity_aware(ok_cells, []))
    _expect_raises("負容量", lambda: allocate_capacity_aware(
        ok_cells, [Shelter(id="A", lat=0.0, lng=0.0, capacity=-1, district="d")]))
    _expect_raises("負人口", lambda: allocate_capacity_aware(
        [PopCell(id="c", lat=0.0, lng=0.0, population=-1)],
        [Shelter(id="A", lat=0.0, lng=0.0, capacity=1, district="d")]))
    _expect_raises("負風險", lambda: allocate_capacity_aware(
        [PopCell(id="c", lat=0.0, lng=0.0, population=1, risk=-0.1)],
        [Shelter(id="A", lat=0.0, lng=0.0, capacity=1, district="d")]))
    _expect_raises("座標超界", lambda: allocate_capacity_aware(
        ok_cells, [Shelter(id="A", lat=91.0, lng=0.0, capacity=1, district="d")]))
    _one = [Shelter(id="A", lat=0.0, lng=0.0, capacity=1, district="d")]
    _expect_raises("非正 budget", lambda: supply_prepositioning(ok_cells, _one, budget_points=0))
    _expect_raises("budget 型別 bool", lambda: supply_prepositioning(ok_cells, _one, budget_points=True))
    _expect_raises("budget 型別 float", lambda: supply_prepositioning(ok_cells, _one, budget_points=2.5))
    _expect_raises("build_evac_plan 非正 budget", lambda: build_evac_plan(ok_cells, _one, supply_budget=0))
    _expect_raises("build_evac_plan budget 型別 bool",
                   lambda: build_evac_plan(ok_cells, _one, supply_budget=True))


def test_determinism_endtoend():
    print("[端到端確定性]")
    cells, shelters = _scenario()
    p1 = build_evac_plan(cells, shelters, supply_budget=5)
    p2 = build_evac_plan(cells, shelters, supply_budget=5)
    import json
    _check("build_evac_plan 相同輸入→相同輸出",
           json.dumps(p1, sort_keys=True) == json.dumps(p2, sort_keys=True))
    _check("payload mode 標記", p1["mode"] == "civil-defense-demo")
    _check("含四大區塊", all(k in p1 for k in (
        "evacuation", "air_defense_capacity_gap", "rescue_supply_prepositioning",
        "comparison_ai_vs_naive")))
    _check("evacuation 誠實鍵", all(k in p1["evacuation"] for k in (
        "unplaced_total", "overcrowding_total", "capacity_respected")))


def main() -> int:
    print("=== PLATFORM-CIVILDEF-EVAC-DEMO 單元承重 ===")
    for t in (test_haversine, test_allow_capacity_hard_constraint, test_naive_vs_ai_quantified,
              test_mutation_relax_constraint_degrades, test_regression_duplicate_ids,
              test_regression_zero_capacity_balance, test_capacity_gap, test_supply_prepositioning,
              test_regression_impact_validation, test_impact_filter, test_deny_validation,
              test_determinism_endtoend):
        t()
    print("=== PASS=%d FAIL=%d ===" % (_PASS, _FAIL))
    return 0 if _FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
