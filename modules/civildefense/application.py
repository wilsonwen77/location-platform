"""民防 demo 應用組裝：由人口區＋避難所＋威脅範圍 → 疏散計畫 payload（AI 最佳化＋naive 對比＋缺口＋配備）。

純民防綠區、確定性、去敏（只用座標/容量/人數聚合，無真人個資）。不做任何武器/火控/targeting。
"""
from __future__ import annotations

import os
from typing import Dict, List, Optional, Tuple

from .domain import (
    PopCell, Shelter, ValidationError,
    allocate_capacity_aware, allocate_naive_nearest, capacity_gap,
    compare_ai_vs_naive, supply_prepositioning, validate_impact,
)


def civildef_realdata_enabled() -> bool:
    """真資料旗標：預設 off（off=合成人口＋無壅塞；on=WorldPop 人口＋壅塞快照/即時）。"""
    return os.environ.get("LOC_ENABLE_CIVILDEF_REALDATA") == "1"


def resolve_population(shelters: List[Shelter], *, use_realdata: bool, cells_n: int = 60,
                       bbox: Optional[Tuple[float, float, float, float]] = None) -> Tuple[List[PopCell], str]:
    """解析人口來源：真資料→WorldPop 格點；否則→合成（與既有 demo 位元一致）。回 (cells, source)。"""
    if use_realdata:
        from .adapters.population_grid import TAIPEI_BBOX, WorldPopPopulationSource
        src = WorldPopPopulationSource(aggregate=2)
        return src.load_population(bbox=bbox or TAIPEI_BBOX), src.source
    from .adapters.synthetic_source import SyntheticPopulationSource
    s = SyntheticPopulationSource(shelters, cells=cells_n)
    return s.load_population(), s.source


def resolve_congestion(*, use_realdata: bool):
    """解析壅塞來源：真資料→TDX 即時/快照/mock 分級 fallback；否則→None（不套壅塞、位元一致）。"""
    if not use_realdata:
        return None
    from .adapters.road_congestion import TdxCongestionSource
    return TdxCongestionSource().load_congestion()


def build_evac_plan(cells: List[PopCell], shelters: List[Shelter], *,
                    impact: Optional[Dict] = None, supply_budget: int = 10,
                    congestion: Optional[object] = None) -> Dict:
    """組裝疏散計畫 demo 輸出：①AI 容量＋壅塞感知分配 ②防空容量缺口 ③救難配備預置 ④naive 對比指標。

    回確定性 payload（供前端視覺化卡 /v1/civildef/evac-plan 消費）。容量硬約束由 AI 分配保證。
    congestion：具 `.factor(lat1,lng1,lat2,lng2)->倍率` 的壅塞模型（ports.CongestionModel）或 None。
    None＝不套壅塞（與既有 demo 位元一致）；有壅塞時僅 AI 繞開壅塞，naive 仍只看純距離（對比凸顯價值）。
    """
    if isinstance(supply_budget, bool) or not isinstance(supply_budget, int):
        raise ValidationError("supply_budget 須為整數")
    if supply_budget <= 0:
        raise ValidationError("supply_budget 須為正整數")
    validate_impact(impact)
    cong_factor = None
    cong_source = "none"
    if congestion is not None:
        if not hasattr(congestion, "factor"):
            raise ValidationError("congestion 須具 factor(lat1,lng1,lat2,lng2) 方法")
        cong_factor = congestion.factor
        cong_source = getattr(congestion, "source", "unknown")
    ai = allocate_capacity_aware(cells, shelters, impact=impact, congestion_factor=cong_factor)
    naive = allocate_naive_nearest(cells, shelters, impact=impact)
    gap = capacity_gap(cells, shelters, impact=impact)
    supply = supply_prepositioning(cells, shelters, budget_points=supply_budget, impact=impact)
    comparison = compare_ai_vs_naive(ai, naive)
    served_pop = gap["demand"]
    payload: Dict = {
        "mode": "civil-defense-demo",
        "impact": impact,
        "shelter_count": len(shelters),
        "population_in_impact": served_pop,
        "evacuation": {
            "assignments": [
                {"cell_id": c, "shelter_id": s, "people": n, "distance_km": d}
                for (c, s, n, d) in ai["assignments"]
            ],
            "per_cell_unplaced": ai["per_cell_unplaced"],
            "unplaced_total": ai["unplaced_total"],
            "overcrowding_total": ai["overcrowding_total"],
            "max_distance_km": ai["max_distance_km"],
            "avg_distance_km": ai["avg_distance_km"],
            "max_evac_minutes": ai["max_evac_minutes"],
            "avg_evac_minutes": ai["avg_evac_minutes"],
            "capacity_respected": ai["capacity_respected"],
        },
        "shelter_utilization": [
            {"shelter_id": s.id, "lat": s.lat, "lng": s.lng, "capacity": s.capacity,
             "assigned": ai["assigned_total"][s.id], "utilization": round(ai["utilization"][s.id], 4),
             "district": s.district}
            for s in shelters
        ],
        "air_defense_capacity_gap": gap,
        "rescue_supply_prepositioning": supply,
        "comparison_ai_vs_naive": comparison,
    }
    # 壅塞區塊僅在實際套用壅塞時加入（旗標 off／無壅塞→不加，與既有 demo payload 逐鍵逐序位元一致）。
    if congestion is not None:
        payload["congestion"] = {
            "aware": ai["congestion_aware"],
            "source": cong_source,
            "method": getattr(congestion, "method", "route-midpoint-approx"),
            "captured_at": getattr(congestion, "captured_at", None),
            "note": "壅塞以路線直線中點近似（非真實路網/路段相交）；level 為正規化嚴重度(0=暢通)",
        }
    return payload
