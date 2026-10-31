// 民防疏散 AI 演示：/v1/civildef/evac-plan 回應型別＋視覺化輔助（純民防、無武器）。
// 後端 payload 形狀見 modules/civildefense/application.build_evac_plan。

export interface ImpactCircle {
  lat: number;
  lng: number;
  radius_km: number;
}

export interface EvacAssignment {
  cell_id: string;
  shelter_id: string;
  people: number;
  distance_km: number;
}

export interface ShelterUtil {
  shelter_id: string;
  lat: number;
  lng: number;
  capacity: number;
  assigned: number;
  utilization: number;
  district: string;
}

export interface CapacityGap {
  demand: number;
  capacity: number;
  gap: number;
  surplus: number;
  capacity_by_district: Record<string, number>;
}

export interface SupplyPlacement {
  shelter_id: string;
  weight: number;
  units: number;
}

export interface Comparison {
  ai_overcrowding: number;
  naive_overcrowding: number;
  overcrowding_avoided: number;
  ai_unplaced: number;
  naive_unplaced: number;
  ai_capacity_respected: boolean;
  naive_capacity_respected: boolean;
  ai_util_stddev: number;
  naive_util_stddev: number;
  util_balance_comparable: boolean;
  util_balance_improved: boolean | null;
  ai_max_distance_km: number;
  naive_max_distance_km: number;
}

export interface EvacPlan {
  mode: string;
  impact: ImpactCircle | null;
  shelter_count: number;
  population_in_impact: number;
  evacuation: {
    assignments: EvacAssignment[];
    per_cell_unplaced: Record<string, number>;
    unplaced_total: number;
    overcrowding_total: number;
    max_distance_km: number;
    avg_distance_km: number;
    max_evac_minutes: number;
    avg_evac_minutes: number;
    capacity_respected: boolean;
  };
  shelter_utilization: ShelterUtil[];
  air_defense_capacity_gap: CapacityGap;
  rescue_supply_prepositioning: SupplyPlacement[];
  comparison_ai_vs_naive: Comparison;
  congestion?: {
    aware: boolean;
    source: string;
    method: string;
    captured_at: string | null;
    note: string;
  };
  data_source?: { population: string; realdata: boolean };
}

// 避難所負載色碼（科技感 HUD）：綠=餘裕、黃=接近滿、紅=溢出/滿載。
export function loadColor(util: number): string {
  if (util > 1.0) return "#ff5a52"; // 溢出（理論上 AI 硬約束下不會發生，naive 會）
  if (util >= 0.85) return "#ffba08"; // 接近滿
  if (util > 0) return "#00c2e0"; // 有分配、餘裕
  return "#3a4a5a"; // 未使用
}

export function loadLabel(util: number): string {
  if (util > 1.0) return "溢出";
  if (util >= 0.85) return "接近滿";
  if (util > 0) return "餘裕";
  return "未使用";
}

export function pct(n: number): string {
  return `${Math.round(n * 100)}%`;
}
