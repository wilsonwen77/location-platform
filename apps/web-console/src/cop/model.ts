// 態勢感知作戰圖（COP）資料模型：規格 22 §一（室外 GPS 模式）＋ 05 W02。
// 讀 GET /v1/positions/latest 回傳 {items, server_time}；每筆為 PositionEstimate（契約 03）。

export type QualityBand = "excellent" | "good" | "fair" | "poor" | "stale";

export interface LivePosition {
  id: string;
  assetId: string;
  estimatedAt: string;
  sourceType: string;
  latitude: number | null;
  longitude: number | null;
  accuracyM: number | null;
  floorId: string | null;
  localX: number | null;
  localY: number | null;
  zoneId: string | null;
  qualityScore: number;
  qualityBand: QualityBand;
  simulated: boolean;
}

export interface LatestPositions {
  items: LivePosition[];
  serverTime: string;
}

export type LocalPoint = readonly [number, number];
export interface IndoorWall {
  start: LocalPoint;
  end: LocalPoint;
}
export interface IndoorZone {
  id: string;
  label: string;
  polygon: readonly LocalPoint[];
}
export interface IndoorFloorGeometry {
  floorId: string;
  widthM: number;
  heightM: number;
  walls: readonly IndoorWall[];
  zones: readonly IndoorZone[];
}

export type PositionDisplayState = "live" | "indoor" | "stale" | "unknown";
export const POSITION_STALE_MS = 60_000;

const BANDS: QualityBand[] = ["excellent", "good", "fair", "poor", "stale"];

function toNum(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}
function toStr(v: unknown): string | null {
  return typeof v === "string" && v.length > 0 ? v : null;
}

function normalizePosition(raw: unknown): LivePosition {
  const r = (raw ?? {}) as Record<string, unknown>;
  const band = BANDS.includes(r.quality_band as QualityBand) ? (r.quality_band as QualityBand) : "stale";
  return {
    id: toStr(r.id) ?? "",
    assetId: toStr(r.asset_id) ?? "",
    estimatedAt: toStr(r.estimated_at) ?? "",
    sourceType: toStr(r.source_type) ?? "unknown",
    latitude: toNum(r.latitude),
    longitude: toNum(r.longitude),
    accuracyM: toNum(r.accuracy_m),
    floorId: toStr(r.floor_id),
    localX: toNum(r.local_x),
    localY: toNum(r.local_y),
    zoneId: toStr(r.zone_id),
    qualityScore: toNum(r.quality_score) ?? 0,
    qualityBand: band,
    simulated: r.simulated === true,
  };
}

export function normalizeLatestPositions(raw: unknown): LatestPositions {
  const r = (raw ?? {}) as Record<string, unknown>;
  const items = Array.isArray(r.items) ? r.items.map(normalizePosition) : [];
  return { items, serverTime: toStr(r.server_time) ?? new Date().toISOString() };
}

function localPoint(value: unknown, widthM: number, heightM: number): LocalPoint | null {
  if (!Array.isArray(value) || value.length !== 2) return null;
  const x = value[0];
  const y = value[1];
  if (typeof x !== "number" || !Number.isFinite(x) || typeof y !== "number" || !Number.isFinite(y)) return null;
  if (x < 0 || y < 0 || x > widthM || y > heightM) return null;
  return [x, y];
}

/**
 * 樓層幾何的前端契約驗證。這裡只接受公尺座標，不把經緯度混進室內平面圖。
 */
export function parseIndoorFloorGeometry(raw: unknown): IndoorFloorGeometry {
  const value = (raw ?? {}) as Record<string, unknown>;
  const floorId = toStr(value.floor_id);
  const widthM = toNum(value.width_m);
  const heightM = toNum(value.height_m);
  if (!floorId || widthM === null || heightM === null || widthM <= 0 || heightM <= 0) {
    throw new Error("樓層幾何必須有 floor_id、正數 width_m 與 height_m");
  }
  const wallsRaw = value.walls;
  const zonesRaw = value.zones;
  if (!Array.isArray(wallsRaw) || !Array.isArray(zonesRaw)) throw new Error("樓層幾何缺少 walls 或 zones 陣列");
  const walls: IndoorWall[] = wallsRaw.map((rawWall, index) => {
    const wall = (rawWall ?? {}) as Record<string, unknown>;
    const start = localPoint(wall.start, widthM, heightM);
    const end = localPoint(wall.end, widthM, heightM);
    if (!start || !end) throw new Error(`第 ${index + 1} 條牆線座標無效`);
    return { start, end };
  });
  const zones: IndoorZone[] = zonesRaw.map((rawZone, index) => {
    const zone = (rawZone ?? {}) as Record<string, unknown>;
    const id = toStr(zone.id);
    const label = toStr(zone.label);
    const polygonRaw = zone.polygon;
    if (!id || !label || !Array.isArray(polygonRaw) || polygonRaw.length < 3) throw new Error(`第 ${index + 1} 個區域資料無效`);
    const polygon = polygonRaw.map((point) => localPoint(point, widthM, heightM));
    if (polygon.some((point) => point === null)) throw new Error(`第 ${index + 1} 個區域超出樓層邊界`);
    return { id, label, polygon: polygon as LocalPoint[] };
  });
  return { floorId, widthM, heightM, walls, zones };
}

// 規格 05 W02：stale=灰；品質越高越綠。顏色為 marker 用。
export function qualityColor(band: QualityBand): string {
  switch (band) {
    case "excellent": return "#16a34a";
    case "good": return "#65a30d";
    case "fair": return "#ca8a04";
    case "poor": return "#dc2626";
    case "stale": default: return "#9ca3af";
  }
}

export function qualityLabel(band: QualityBand): string {
  switch (band) {
    case "excellent": return "極佳";
    case "good": return "良好";
    case "fair": return "普通";
    case "poor": return "不佳";
    case "stale": default: return "過期";
  }
}

// 只有帶經緯度的點才能畫在 2D 世界地圖上（室內 local_x/y 另模式，規格 22 §一）。
export function geoPositions(items: LivePosition[]): LivePosition[] {
  return items.filter((p) => p.latitude !== null && p.longitude !== null);
}

/** 只整理真的有樓層編號的室內點；沒有樓層的資料保留在 unknown 狀態。 */
export function indoorFloorIds(items: LivePosition[]): string[] {
  return [...new Set(items
    .filter((p) => p.localX !== null && p.localY !== null && p.floorId !== null)
    .map((p) => p.floorId as string))].sort((a, b) => a.localeCompare(b, "zh-Hant"));
}

export function indoorPositions(items: LivePosition[], floorId: string): LivePosition[] {
  return items.filter((p) =>
    p.localX !== null && p.localY !== null && p.floorId === floorId,
  );
}

export function positionIsStale(position: LivePosition, nowMs = Date.now()): boolean {
  if (position.qualityBand === "stale") return true;
  const measuredMs = Date.parse(position.estimatedAt);
  return Number.isFinite(measuredMs) && nowMs - measuredMs > POSITION_STALE_MS;
}

// 地圖顯示邊界：室內點不能硬轉成戶外經緯度；沒有新資料時要誠實顯示狀態。
export function positionDisplayState(position: LivePosition, nowMs = Date.now()): PositionDisplayState {
  if (positionIsStale(position, nowMs) && position.latitude !== null && position.longitude !== null) {
    return "stale";
  }
  if (position.latitude !== null && position.longitude !== null) return "live";
  if (position.localX !== null && position.localY !== null) return "indoor";
  return "unknown";
}

/**
 * 給詳情卡與無障礙文字使用的座標說明。
 * 室內點只顯示 local 座標，未知時明確說明，避免把 null 顯示成 undefined。
 */
export function positionCoordinateLabel(position: LivePosition): string {
  if (position.latitude !== null && position.longitude !== null) {
    return `${position.latitude.toFixed(5)}, ${position.longitude.toFixed(5)}`;
  }
  if (position.localX !== null && position.localY !== null) {
    const floor = position.floorId ? `（${position.floorId}）` : "";
    return `室內 X=${position.localX.toFixed(2)}, Y=${position.localY.toFixed(2)}${floor}`;
  }
  return "尚無可用座標";
}
