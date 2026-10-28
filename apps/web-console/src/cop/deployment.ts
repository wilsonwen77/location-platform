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
}

export const ASSET_META: Record<AssetKind, { label: string; glyph: string; color: string }> = {
  person: { label: "人員", glyph: "👤", color: "#0ea5e9" },
  equipment: { label: "設備", glyph: "🔧", color: "#8b5cf6" },
  supply: { label: "物資", glyph: "📦", color: "#f59e0b" },
  vehicle: { label: "車輛", glyph: "🚚", color: "#10b981" },
};

export const ASSET_KINDS: AssetKind[] = ["person", "equipment", "supply", "vehicle"];

// 範例部署（示意，非真實部署）。接後端後移除。
export const SAMPLE_DEPLOYMENT: DeployAsset[] = [
  { id: "p-1", kind: "person", name: "巡查小組 A（範例）", lng: 121.5480, lat: 25.0500 },
  { id: "p-2", kind: "person", name: "巡查小組 B（範例）", lng: 121.5230, lat: 25.0410 },
  { id: "e-1", kind: "equipment", name: "通訊中繼站（範例）", lng: 121.5600, lat: 25.0380 },
  { id: "e-2", kind: "equipment", name: "感測基站（範例）", lng: 121.5100, lat: 25.0550 },
  { id: "s-1", kind: "supply", name: "物資集結點（範例）", lng: 121.5350, lat: 25.0250 },
  { id: "v-1", kind: "vehicle", name: "運輸車隊 1（範例）", lng: 121.5420, lat: 25.0650 },
  { id: "v-2", kind: "vehicle", name: "運輸車隊 2（範例）", lng: 121.5050, lat: 25.0300 },
];
