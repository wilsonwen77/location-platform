// OSM 公益 OSRM router 客戶端 + 中文/英文 turn-by-turn 文字步驟。
// Endpoint: router.project-osrm.org (OSM 社群公用、無 key、BSD-2、台灣覆蓋 OK)。
// 僅 MVP：畫線 + 文字步驟；不做 GPS 跟隨、不做重算、不做語音。
import type { ShowcaseLocale } from "./i18nShowcase";

export type RouteProfile = "driving" | "walking" | "cycling";

export interface RouteStep {
  instruction: { "zh-TW": string; en: string };
  distance: number;   // meters
  duration: number;   // seconds
  name?: string;      // 街道名
  location: [number, number]; // step 起始點座標 (lon, lat)
}

export interface RouteResult {
  geometry: GeoJSON.LineString;
  distance: number;   // meters (total)
  duration: number;   // seconds (total)
  steps: RouteStep[];
}

const OSRM_BASE = "https://router.project-osrm.org/route/v1";

export async function fetchRoute(
  from: [number, number],
  to: [number, number],
  profile: RouteProfile = "driving",
): Promise<RouteResult> {
  const url = `${OSRM_BASE}/${profile}/${from[0]},${from[1]};${to[0]},${to[1]}?overview=full&geometries=geojson&steps=true&annotations=false`;
  const r = await fetch(url, { headers: { "Accept": "application/json" } });
  if (!r.ok) throw new Error(`OSRM request failed: ${r.status}`);
  const data = await r.json() as OSRMResponse;
  if (!data.routes?.length) throw new Error("No route found");
  const route = data.routes[0];
  const steps: RouteStep[] = [];
  for (const leg of route.legs ?? []) {
    for (const s of leg.steps ?? []) {
      steps.push({
        instruction: formatInstruction(s),
        distance: s.distance,
        duration: s.duration,
        name: s.name,
        location: s.maneuver.location,
      });
    }
  }
  return {
    geometry: route.geometry,
    distance: route.distance,
    duration: route.duration,
    steps,
  };
}

interface OSRMResponse {
  routes: Array<{
    geometry: GeoJSON.LineString;
    distance: number;
    duration: number;
    legs: Array<{ steps: OSRMStep[] }>;
  }>;
}

interface OSRMStep {
  distance: number;
  duration: number;
  name: string;
  maneuver: { type: string; modifier?: string; bearing_before?: number; bearing_after?: number; location: [number, number] };
}

// OSRM type/modifier → 中英文文字指示
function formatInstruction(s: OSRMStep): { "zh-TW": string; en: string } {
  const t = s.maneuver.type;
  const mod = s.maneuver.modifier;
  const road = s.name || "";

  const TURN_ZH: Record<string, string> = {
    "left": "左轉", "right": "右轉",
    "slight left": "稍微左轉", "slight right": "稍微右轉",
    "sharp left": "急左轉", "sharp right": "急右轉",
    "straight": "直行", "uturn": "迴轉",
  };
  const TURN_EN: Record<string, string> = {
    "left": "Turn left", "right": "Turn right",
    "slight left": "Slight left", "slight right": "Slight right",
    "sharp left": "Sharp left", "sharp right": "Sharp right",
    "straight": "Continue straight", "uturn": "Make a U-turn",
  };

  if (t === "depart") {
    return {
      "zh-TW": road ? `從${road}出發` : "從起點出發",
      en: road ? `Start on ${road}` : "Depart from origin",
    };
  }
  if (t === "arrive") {
    return { "zh-TW": "抵達目的地", en: "Arrive at destination" };
  }
  if (t === "roundabout" || t === "rotary") {
    return { "zh-TW": `進入圓環${road ? `、往${road}` : ""}`, en: `Enter roundabout${road ? ` toward ${road}` : ""}` };
  }
  if (t === "merge") {
    return { "zh-TW": `併入${road || "道路"}`, en: `Merge onto ${road || "road"}` };
  }
  if (t === "on ramp" || t === "off ramp") {
    return { "zh-TW": `走${t === "on ramp" ? "上" : "下"}匝道${road ? `、往${road}` : ""}`, en: `${t === "on ramp" ? "Take the on" : "Take the off"} ramp${road ? ` toward ${road}` : ""}` };
  }
  if (t === "fork") {
    return { "zh-TW": `於岔路${mod ? TURN_ZH[mod] ?? "" : ""}${road ? `、往${road}` : ""}`, en: `At the fork${mod ? ` ${TURN_EN[mod] ?? ""}` : ""}${road ? ` toward ${road}` : ""}` };
  }
  // turn / new name / continue 等預設
  const verb_zh = mod ? TURN_ZH[mod] ?? "繼續行駛" : "繼續行駛";
  const verb_en = mod ? TURN_EN[mod] ?? "Continue" : "Continue";
  return {
    "zh-TW": road ? `${verb_zh}至${road}` : verb_zh,
    en: road ? `${verb_en} onto ${road}` : verb_en,
  };
}

// 格式化距離/時間（中英文）
export function formatDistance(meters: number, locale: ShowcaseLocale): string {
  if (meters < 1000) return `${Math.round(meters)} ${locale === "en" ? "m" : "公尺"}`;
  const km = (meters / 1000).toFixed(1);
  return `${km} ${locale === "en" ? "km" : "公里"}`;
}

// Haversine 公尺距離
export function haversine(a: [number, number], b: [number, number]): number {
  const R = 6371000;
  const toRad = (d: number) => d * Math.PI / 180;
  const dLat = toRad(b[1] - a[1]);
  const dLon = toRad(b[0] - a[0]);
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(a[1])) * Math.cos(toRad(b[1])) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(s));
}

// 計算點到 LineString 最短距離（公尺）— 偏離重算用
export function distanceToLineString(point: [number, number], line: GeoJSON.LineString): number {
  let best = Infinity;
  const coords = line.coordinates as [number, number][];
  for (let i = 0; i < coords.length - 1; i++) {
    best = Math.min(best, pointToSegmentMeters(point, coords[i], coords[i + 1]));
  }
  return best;
}

// 點到線段的垂直距離（球面近似、短距離內誤差小）
function pointToSegmentMeters(p: [number, number], a: [number, number], b: [number, number]): number {
  // 把 lon/lat 換成平面米（用 a 作為參考點的切平面）
  const toMeters = (lon: number, lat: number): [number, number] => {
    const lat0 = a[1] * Math.PI / 180;
    const mPerDegLat = 111320;
    const mPerDegLon = 111320 * Math.cos(lat0);
    return [(lon - a[0]) * mPerDegLon, (lat - a[1]) * mPerDegLat];
  };
  const [px, py] = toMeters(p[0], p[1]);
  const [ax, ay] = [0, 0];
  const [bx, by] = toMeters(b[0], b[1]);
  const dx = bx - ax, dy = by - ay;
  const len2 = dx * dx + dy * dy;
  if (len2 === 0) return Math.sqrt(px * px + py * py);
  let t = ((px - ax) * dx + (py - ay) * dy) / len2;
  t = Math.max(0, Math.min(1, t));
  const qx = ax + t * dx, qy = ay + t * dy;
  return Math.sqrt((px - qx) ** 2 + (py - qy) ** 2);
}

// 找 geometry 上距離目標點最近的頂點索引
export function nearestVertexIndex(geom: GeoJSON.LineString, point: [number, number]): number {
  let best = 0, bestD = Infinity;
  for (let i = 0; i < geom.coordinates.length; i++) {
    const d = haversine(point, geom.coordinates[i] as [number, number]);
    if (d < bestD) { bestD = d; best = i; }
  }
  return best;
}

// 給 steps 陣列、找出哪一 step 的起始頂點距離當前位置最近（跳過已經過的）
export function stepIndexForPosition(
  steps: RouteStep[],
  stepStartVertexIdx: number[],  // 每 step 對應 geometry 起始頂點 index
  currentVertexIdx: number,
): number {
  for (let i = stepStartVertexIdx.length - 1; i >= 0; i--) {
    if (currentVertexIdx >= stepStartVertexIdx[i]) return Math.min(i, steps.length - 1);
  }
  return 0;
}

// 用 maneuver.modifier 轉箭頭字元
export function maneuverArrow(instruction: string): string {
  if (/U-turn|迴轉/i.test(instruction)) return "↶";
  if (/Sharp left|急左/.test(instruction)) return "↖";
  if (/Sharp right|急右/.test(instruction)) return "↗";
  if (/Slight left|稍微左/.test(instruction)) return "⬉";
  if (/Slight right|稍微右/.test(instruction)) return "⬈";
  if (/Turn left|左轉/.test(instruction)) return "⬅";
  if (/Turn right|右轉/.test(instruction)) return "➡";
  if (/Arrive|抵達/.test(instruction)) return "🏁";
  if (/Depart|出發|Start/.test(instruction)) return "🚩";
  if (/roundabout|圓環/i.test(instruction)) return "⟳";
  return "⬆"; // straight / continue
}

export function formatDuration(seconds: number, locale: ShowcaseLocale): string {
  const mins = Math.round(seconds / 60);
  if (mins < 60) return `${mins} ${locale === "en" ? "min" : "分鐘"}`;
  const h = Math.floor(mins / 60);
  const m = mins % 60;
  return locale === "en" ? `${h}h ${m}m` : `${h} 小時 ${m} 分鐘`;
}
