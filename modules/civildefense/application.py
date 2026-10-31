"""民防 demo 應用組裝：由人口區＋避難所＋威脅範圍 → 疏散計畫 payload（AI 最佳化＋naive 對比＋缺口＋配備）。

純民防綠區、確定性、去敏（只用座標/容量/人數聚合，無真人個資）。不做任何武器/火控/targeting。
"""
from __future__ import annotations

from typing import Dict, List, Optional

from .domain import (
    PopCell, Shelter, ValidationError,
    allocate_capacity_aware, allocate_naive_nearest, capacity_gap,
    compare_ai_vs_naive, supply_prepositioning, validate_impact,
)


def build_evac_plan(cells: List[PopCell], shelters: List[Shelter], *,
                    impact: Optional[Dict] = None, supply_budget: int = 10) -> Dict:
    """組裝疏散計畫 demo 輸出：①AI 容量感知分配 ②防空容量缺口 ③救難配備預置 ④naive 對比指標。

    回確定性 payload（供前端視覺化卡 /v1/civildef/evac-plan 消費）。容量硬約束由 AI 分配保證。
    """
    if isinstance(supply_budget, bool) or not isinstance(supply_budget, int):
        raise ValidationError("supply_budget 須為整數")
    if supply_budget <= 0:
        raise ValidationError("supply_budget 須為正整數")
    validate_impact(impact)
    ai = allocate_capacity_aware(cells, shelters, impact=impact)
    naive = allocate_naive_nearest(cells, shelters, impact=impact)
    gap = capacity_gap(cells, shelters, impact=impact)
    supply = supply_prepositioning(cells, shelters, budget_points=supply_budget, impact=impact)
    comparison = compare_ai_vs_naive(ai, naive)
    served_pop = gap["demand"]
    return {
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
