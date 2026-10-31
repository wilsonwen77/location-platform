// 佈置層：自方資產部署點位（人員/設備/物資/車輛）。
// POC 用範例點位（台北示意）；之後接後端資產類型（需擴 positions 回傳 asset_type，另卡）即換真資料。
// 純自方部署/後勤視圖；不含敵情、不含目標指引（見規格 22 §十）。

export type AssetKind = "person" | "equipment" | "supply" | "vehicle";

export interface DeployAsset {
  id: string;
  kind: AssetKind;
  name: string;
  lng: number;
  lat: number;
  note?: string;
  route?: [number, number][]; // 移動模擬路徑 [lng,lat]...；有則沿路徑移動
}

// 沿路徑插值：step 為遞增浮點，往返循環；回傳目前 [lng,lat]。
export function routePosition(route: [number, number][], step: number): [number, number] {
  if (route.length < 2) return route[0] ?? [0, 0];
  const segs = route.length - 1;
  const cycle = segs * 2; // 來回
  const p = ((step % cycle) + cycle) % cycle;
  const fwd = p < segs;
  const local = fwd ? p : cycle - p; // 0..segs
  const i = Math.min(Math.floor(local), segs - 1);
  const f = local - i;
  const a = route[i]!, b = route[i + 1]!;
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
}

export const ASSET_META: Record<AssetKind, { label: string; glyph: string; color: string }> = {
  person: { label: "人員", glyph: "👤", color: "#0ea5e9" },
  equipment: { label: "設備", glyph: "🔧", color: "#8b5cf6" },
  supply: { label: "物資", glyph: "📦", color: "#f59e0b" },
  vehicle: { label: "車輛", glyph: "🚚", color: "#10b981" },
};

export const ASSET_KINDS: AssetKind[] = ["person", "equipment", "supply", "vehicle"];

// 範例部署（示意，非真實部署）。接後端後移除。車隊/巡查帶 route＝移動模擬。
export const SAMPLE_DEPLOYMENT: DeployAsset[] = [
  { id: "p-1", kind: "person", name: "巡查小組 A（範例）", lng: 121.5480, lat: 25.0500,
    route: [[121.5480, 25.0500], [121.5540, 25.0470], [121.5580, 25.0520]] },
  { id: "p-2", kind: "person", name: "巡查小組 B（範例）", lng: 121.5230, lat: 25.0410 },
  { id: "e-1", kind: "equipment", name: "通訊中繼站（範例）", lng: 121.5600, lat: 25.0380 },
  { id: "e-2", kind: "equipment", name: "感測基站（範例）", lng: 121.5100, lat: 25.0550 },
  { id: "s-1", kind: "supply", name: "物資集結點（範例）", lng: 121.5350, lat: 25.0250 },
  { id: "v-1", kind: "vehicle", name: "運輸車隊 1（範例）", lng: 121.5420, lat: 25.0650,
    route: [[121.5420, 25.0650], [121.5330, 25.0560], [121.5250, 25.0470], [121.5180, 25.0400]] },
  { id: "v-2", kind: "vehicle", name: "運輸車隊 2（範例）", lng: 121.5050, lat: 25.0300,
    route: [[121.5050, 25.0300], [121.5150, 25.0330], [121.5250, 25.0310]] },
];

// 未來配置（規劃中佈署，示意）。以虛線/半透明標記呈現，供審視。
export const SAMPLE_PLANNED: DeployAsset[] = [
  { id: "pl-1", kind: "equipment", name: "規劃：新感測基站（範例）", lng: 121.5700, lat: 25.0600 },
  { id: "pl-2", kind: "person", name: "規劃：增派巡查點（範例）", lng: 121.5150, lat: 25.0250 },
  { id: "pl-3", kind: "supply", name: "規劃：前進物資點（範例）", lng: 121.5550, lat: 25.0300 },
];
