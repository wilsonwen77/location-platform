"""民防疏散最佳化 純函式領域（確定性、無 I/O、無 DB）。

純民防綠區：疏散分配/防空容量缺口/救難配備預置；**無武器/火控/targeting**。
確定性：相同輸入必得相同輸出（排序皆含穩定 tie-break by id）。去敏：只用座標/容量/人數聚合，不含真人個資。
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

# 壅塞倍率函式型別：(起 lat, 起 lng, 終 lat, 終 lng) -> 倍率(>=1，1.0＝暢通)。None＝不加權（旗標 off 位元一致）。
CongestionFactor = Optional[Callable[[float, float, float, float], float]]

_EARTH_KM = 6371.0088
# 疏散步行速度預設（公尺/分）：約 4 km/h 成人避難步速（保守）。
DEFAULT_WALK_M_PER_MIN = 66.7


class ValidationError(ValueError):
    """民防 demo 輸入驗證錯誤。"""


@dataclass(frozen=True)
class Shelter:
    id: str
    lat: float
    lng: float
    capacity: int
    district: str = ""


@dataclass(frozen=True)
class PopCell:
    id: str
    lat: float
    lng: float
    population: int
    risk: float = 1.0  # 風險權重（>=0），救難配備預置加權用；預設 1。


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """兩 WGS84 點大圓距離（公里）。確定性純函式。"""
    rlat1, rlat2 = math.radians(lat1), math.radians(lat2)
    dlat = math.radians(lat2 - lat1)
    dlng = math.radians(lng2 - lng1)
    a = math.sin(dlat / 2) ** 2 + math.cos(rlat1) * math.cos(rlat2) * math.sin(dlng / 2) ** 2
    return 2 * _EARTH_KM * math.asin(min(1.0, math.sqrt(a)))


def _finite(x: float) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _validate(cells: List[PopCell], shelters: List[Shelter]) -> None:
    if not shelters:
        raise ValidationError("shelters 不可為空")
    seen_s = set()
    for s in shelters:
        if s.id in seen_s:
            raise ValidationError("shelter id 重複: %s（重複 id 會覆蓋容量、破壞硬約束）" % s.id)
        seen_s.add(s.id)
        if not (_finite(s.lat) and _finite(s.lng)):
            raise ValidationError("shelter 座標須為有限數值: %s" % s.id)
        if s.capacity < 0:
            raise ValidationError("shelter capacity 不可為負: %s" % s.id)
        if not (-90 <= s.lat <= 90 and -180 <= s.lng <= 180):
            raise ValidationError("shelter 座標超出範圍: %s" % s.id)
    seen_c = set()
    for c in cells:
        if c.id in seen_c:
            raise ValidationError("cell id 重複: %s（重複 id 會覆蓋 overflow 統計、謊報安置）" % c.id)
        seen_c.add(c.id)
        if not (_finite(c.lat) and _finite(c.lng)):
            raise ValidationError("cell 座標須為有限數值: %s" % c.id)
        if not (-90 <= c.lat <= 90 and -180 <= c.lng <= 180):
            raise ValidationError("cell 座標超出範圍: %s" % c.id)
        if c.population < 0:
            raise ValidationError("population 不可為負: %s" % c.id)
        if c.risk < 0:
            raise ValidationError("risk 不可為負: %s" % c.id)


def validate_impact(impact: Optional[Dict]) -> None:
    """驗證威脅影響範圍（圓）：lat/lng 有限且在界內、radius_km 有限且 >=0。None 允許（全納入）。"""
    if impact is None:
        return
    if not isinstance(impact, dict) or not {"lat", "lng", "radius_km"} <= set(impact):
        raise ValidationError("impact 須含 lat/lng/radius_km")
    lat, lng, r = impact.get("lat"), impact.get("lng"), impact.get("radius_km")
    if not (_finite(lat) and _finite(lng) and _finite(r)):
        raise ValidationError("impact lat/lng/radius_km 須為有限數值")
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        raise ValidationError("impact 座標超出範圍")
    if r < 0:
        raise ValidationError("impact radius_km 不可為負")


def _in_impact(cell: PopCell, impact: Optional[Dict]) -> bool:
    """威脅影響範圍：{'lat','lng','radius_km'}（圓）。None＝全部納入。確定性。"""
    if impact is None:
        return True
    d = haversine_km(cell.lat, cell.lng, float(impact["lat"]), float(impact["lng"]))
    return d <= float(impact["radius_km"])


def allocate_capacity_aware(cells: List[PopCell], shelters: List[Shelter], *,
                            impact: Optional[Dict] = None,
                            walk_m_per_min: float = DEFAULT_WALK_M_PER_MIN,
                            congestion_factor: CongestionFactor = None) -> Dict:
    """AI 最佳化疏散分配：容量感知（硬約束不超載）＋壅塞感知就近成本＋滿則溢至次近（負載自然分散）。

    流程（確定性）：影響範圍內人口區，依 (人口降序, id) 處理；每區人口依「有效成本(距離×壅塞倍率), shelter id」
    排序就近指派，滿則溢至次近；任一 shelter assigned 不得超過 capacity（硬約束）。總容量不足才有 unplaced。
    壅塞：congestion_factor 為 None 時倍率恆 1.0＝純距離排序（與無壅塞版位元一致，保旗標 off 回歸）；
    有壅塞時 AI 會繞開壅塞避難所（naive 仍只看純距離，對比凸顯壅塞感知價值）。距離統計仍為實體 haversine。
    回：assignments、per_cell_unplaced、utilization、balance_utils（僅容量>0）、max/avg 距離/時間、
    unplaced_total、overcrowding_total（硬約束下恆 0）、capacity_respected、congestion_aware（是否套壅塞）。
    """
    _validate(cells, shelters)
    validate_impact(impact)

    def _eff(cell: PopCell, s: Shelter) -> float:
        d = haversine_km(cell.lat, cell.lng, s.lat, s.lng)
        if congestion_factor is None:
            return d
        return d * congestion_factor(cell.lat, cell.lng, s.lat, s.lng)

    rem: Dict[str, int] = {s.id: s.capacity for s in shelters}
    assigned_total: Dict[str, int] = {s.id: 0 for s in shelters}
    sh_by_id = {s.id: s for s in shelters}
    assignments: List[Tuple[str, str, int, float]] = []
    per_cell_unplaced: Dict[str, int] = {}
    served = [c for c in cells if _in_impact(c, impact)]
    for cell in sorted(served, key=lambda c: (-c.population, c.id)):
        need = cell.population
        cands = sorted(shelters, key=lambda s: (_eff(cell, s), s.id))
        for s in cands:
            if need <= 0:
                break
            take = min(need, rem[s.id])
            if take <= 0:
                continue
            dist = haversine_km(cell.lat, cell.lng, s.lat, s.lng)
            assignments.append((cell.id, s.id, take, round(dist, 4)))
            rem[s.id] -= take
            assigned_total[s.id] += take
            need -= take
        if need > 0:
            per_cell_unplaced[cell.id] = need
    # 加權距離統計（以人數為權）：max、平均。
    weighted = [(d, cnt) for (_, _, cnt, d) in assignments]
    total_people_assigned = sum(cnt for _, cnt in weighted)
    max_dist = max((d for d, _ in weighted), default=0.0)
    avg_dist = (sum(d * cnt for d, cnt in weighted) / total_people_assigned) if total_people_assigned else 0.0
    utilization = {sid: (assigned_total[sid] / sh_by_id[sid].capacity if sh_by_id[sid].capacity else 0.0)
                   for sid in assigned_total}
    # 均衡度只取容量>0 的 shelter（容量 0 的利用率無定義，避免誤導 stddev）。
    balance_utils = [assigned_total[s.id] / s.capacity for s in shelters if s.capacity > 0]
    unplaced_total = sum(per_cell_unplaced.values())
    overcrowding_total = sum(max(0, assigned_total[s.id] - s.capacity) for s in shelters)
    return {
        "assignments": assignments,
        "per_cell_unplaced": per_cell_unplaced,
        "unplaced_total": unplaced_total,
        "overcrowding_total": overcrowding_total,
        "assigned_total": assigned_total,
        "utilization": utilization,
        "balance_utils": balance_utils,
        "max_distance_km": round(max_dist, 4),
        "avg_distance_km": round(avg_dist, 4),
        "max_evac_minutes": round(max_dist * 1000 / walk_m_per_min, 2),
        "avg_evac_minutes": round(avg_dist * 1000 / walk_m_per_min, 2),
        "capacity_respected": overcrowding_total == 0,
        "congestion_aware": congestion_factor is not None,
    }


def allocate_naive_nearest(cells: List[PopCell], shelters: List[Shelter], *,
                           impact: Optional[Dict] = None) -> Dict:
    """對照基準：就近全塞（忽略容量）。每區全部人口塞最近 shelter → 全數安置但可能超載。

    overcrowding_total 定義＝各 shelter assigned 超過 capacity 之總和（容量被忽略所致）；unplaced_total 恆 0
    （naive 一律塞得下，代價是超載）。與 AI 的 unplaced（未安置）為不同量綱，比較時不可直接相減（見 compare）。
    """
    _validate(cells, shelters)
    validate_impact(impact)
    assigned_total: Dict[str, int] = {s.id: 0 for s in shelters}
    dists: List[Tuple[float, int]] = []
    served = [c for c in cells if _in_impact(c, impact)]
    for cell in sorted(served, key=lambda c: (-c.population, c.id)):
        nearest = min(shelters, key=lambda s: (haversine_km(cell.lat, cell.lng, s.lat, s.lng), s.id))
        assigned_total[nearest.id] += cell.population
        dists.append((haversine_km(cell.lat, cell.lng, nearest.lat, nearest.lng), cell.population))
    total_people = sum(cnt for _, cnt in dists)
    max_dist = max((d for d, _ in dists), default=0.0)
    avg_dist = (sum(d * cnt for d, cnt in dists) / total_people) if total_people else 0.0
    overcrowding_total = sum(max(0, assigned_total[s.id] - s.capacity) for s in shelters)
    utilization = {s.id: (assigned_total[s.id] / s.capacity if s.capacity else 0.0) for s in shelters}
    balance_utils = [assigned_total[s.id] / s.capacity for s in shelters if s.capacity > 0]
    return {
        "assigned_total": assigned_total,
        "overcrowding_total": overcrowding_total,
        "unplaced_total": 0,
        "utilization": utilization,
        "balance_utils": balance_utils,
        "max_distance_km": round(max_dist, 4),
        "avg_distance_km": round(avg_dist, 4),
        "capacity_respected": overcrowding_total == 0,
    }


def capacity_gap(cells: List[PopCell], shelters: List[Shelter], *, impact: Optional[Dict] = None) -> Dict:
    """防空準備容量缺口：影響範圍內 需求人數 vs 避難所容量（總計＋依 district）。確定性。"""
    _validate(cells, shelters)
    validate_impact(impact)
    served = [c for c in cells if _in_impact(c, impact)]
    demand = sum(c.population for c in served)
    capacity = sum(s.capacity for s in shelters)
    by_district: Dict[str, int] = {}
    for s in shelters:
        by_district[s.district] = by_district.get(s.district, 0) + s.capacity
    return {
        "demand": demand,
        "capacity": capacity,
        "gap": max(0, demand - capacity),
        "surplus": max(0, capacity - demand),
        "capacity_by_district": dict(sorted(by_district.items())),
    }


def supply_prepositioning(cells: List[PopCell], shelters: List[Shelter], *,
                          budget_points: int, impact: Optional[Dict] = None) -> List[Dict]:
    """救難配備預置建議：依人口×風險加權需求，於避難所中選 budget_points 個預置點，分配權重。確定性。

    以各 shelter 「服務權重」＝鄰近影響範圍人口×風險之和（就近歸屬）排序，取前 budget_points；
    配備數量依權重比例分配（整數、最大餘數法）。契約：**有正加權需求時 units 和恆＝budget_points（不漂移）；
    無任何正加權需求（人口或風險皆 0、或影響範圍內無人口）時回空陣列（和 0，無處可預置）**。
    回 [{shelter_id, weight, units}]。
    """
    _validate(cells, shelters)
    validate_impact(impact)
    if isinstance(budget_points, bool) or not isinstance(budget_points, int):
        raise ValidationError("budget_points 須為整數")
    if budget_points <= 0:
        raise ValidationError("budget_points 須為正整數")
    served = [c for c in cells if _in_impact(c, impact)]
    weight: Dict[str, float] = {s.id: 0.0 for s in shelters}
    for cell in served:
        nearest = min(shelters, key=lambda s: (haversine_km(cell.lat, cell.lng, s.lat, s.lng), s.id))
        weight[nearest.id] += cell.population * cell.risk
    ranked = sorted(shelters, key=lambda s: (-weight[s.id], s.id))
    chosen = [s for s in ranked[:budget_points] if weight[s.id] > 0]
    if not chosen:
        return []
    total_w = sum(weight[s.id] for s in chosen)
    # 最大餘數法分配整數 units（和＝budget_points）。
    raw = [(s.id, budget_points * weight[s.id] / total_w) for s in chosen]
    base = [(sid, int(math.floor(v))) for sid, v in raw]
    allocated = sum(u for _, u in base)
    remainder = sorted(raw, key=lambda kv: (-(kv[1] - math.floor(kv[1])), kv[0]))
    units = dict(base)
    i = 0
    while allocated < budget_points and i < len(remainder):
        units[remainder[i][0]] += 1
        allocated += 1
        i += 1
    return [{"shelter_id": sid, "weight": round(weight[sid], 4), "units": units[sid]}
            for sid in sorted(units, key=lambda k: (-weight[k], k))]


def compare_ai_vs_naive(ai: Dict, naive: Dict) -> Dict:
    """誠實量化對比。兩種「溢出」是不同量綱，分開呈現、不相減：

    - overcrowding（超載）：被塞進超過容量的人數。AI 硬約束下恆 0；naive 忽略容量→可能很大。
    - unplaced（未安置）：因總容量真不足而無處可去的人數。naive 恆 0（硬塞）；AI 僅在真缺口時>0。
    指標 `overcrowding_avoided` ＝ naive_overcrowding − ai_overcrowding（AI 恆 0 故等於 naive_overcrowding）——
    同量綱相減，代表「AI 相對 naive 消除的超載人數」；但它**不**涵蓋未安置人數，`ai_unplaced` 須另外並陳
    （真容量不足時 AI 可能有未安置者，不得被此指標淡化）。均衡度 stddev 僅取容量>0 的 shelter；
    當任一方無容量>0 樣本時均衡「不可判定」，`util_balance_improved` 回 None、`util_balance_comparable` 為 False。
    """
    def _stddev(vals: List[float]) -> float:
        if not vals:
            return 0.0
        m = sum(vals) / len(vals)
        return math.sqrt(sum((v - m) ** 2 for v in vals) / len(vals))
    ai_bal = ai.get("balance_utils", [])
    nv_bal = naive.get("balance_utils", [])
    comparable = len(ai_bal) > 0 and len(nv_bal) > 0
    ai_sd = _stddev(ai_bal)
    nv_sd = _stddev(nv_bal)
    ai_oc = ai["overcrowding_total"]
    nv_oc = naive["overcrowding_total"]
    return {
        # 超載（同量綱，可相減）
        "ai_overcrowding": ai_oc,
        "naive_overcrowding": nv_oc,
        "overcrowding_avoided": nv_oc - ai_oc,
        # 未安置（真實缺口；不同量綱，須與超載並陳、不可相減）
        "ai_unplaced": ai["unplaced_total"],
        "naive_unplaced": naive["unplaced_total"],
        # 容量尊重旗標
        "ai_capacity_respected": ai["capacity_respected"],
        "naive_capacity_respected": naive["capacity_respected"],
        # 均衡度（僅容量>0 的 shelter）；不可判定時誠實回 None，不謊稱改善。
        "ai_util_stddev": round(ai_sd, 6),
        "naive_util_stddev": round(nv_sd, 6),
        "util_balance_comparable": comparable,
        "util_balance_improved": (ai_sd <= nv_sd) if comparable else None,
        # 距離
        "ai_max_distance_km": ai["max_distance_km"],
        "naive_max_distance_km": naive["max_distance_km"],
    }
