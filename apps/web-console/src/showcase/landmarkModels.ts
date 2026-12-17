// 著名地標的簡化 3D 模型（geojson + maplibre fill-extrusion、無需 three.js）
// 2026-12-17 Wilson 指示：101 更像它應有的造型、大概就好不用精修
//
// 台北 101 架構簡化：
// - 中心：約 121.56445, 25.03330（信義路／松智路口）
// - 真實：底盤方座 → 7 節向外張口竹節 → 頂部金屬尖塔 (高 508m)
// - 本模型：7 竹節 + 頂帽 + 尖塔 共 9 features

type Polygon = { type: "Polygon"; coordinates: [number, number][][] };
type Feature = { type: "Feature"; geometry: Polygon; properties: Record<string, unknown> };
type FeatureCollection = { type: "FeatureCollection"; features: Feature[] };

const TAIPEI_101 = { lng: 121.56445, lat: 25.03330 };

// 公尺 → 經緯度位移（approximation）
function metersToDeg(center: { lat: number }, dx_m: number, dy_m: number): [number, number] {
  const dLat = dy_m / 111320;
  const dLng = dx_m / (111320 * Math.cos(center.lat * Math.PI / 180));
  return [dLng, dLat];
}

// 以 center 為中心、halfWidth(m) 的正方形 polygon（4 角 + 封閉點）
function squarePolygon(center: { lng: number; lat: number }, halfWidth_m: number): [number, number][][] {
  const corners: [number, number][] = [];
  for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]]) {
    const [dLng, dLat] = metersToDeg(center, sx * halfWidth_m, sy * halfWidth_m);
    corners.push([center.lng + dLng, center.lat + dLat]);
  }
  return [corners];
}

// 以 center 為中心、halfWidth(m) 繞 angle(deg) 的方形
function rotatedSquare(center: { lng: number; lat: number }, halfWidth_m: number, angleDeg: number): [number, number][][] {
  const corners: [number, number][] = [];
  const a = angleDeg * Math.PI / 180;
  const cos = Math.cos(a), sin = Math.sin(a);
  for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]]) {
    const rx = sx * halfWidth_m * cos - sy * halfWidth_m * sin;
    const ry = sx * halfWidth_m * sin + sy * halfWidth_m * cos;
    const [dLng, dLat] = metersToDeg(center, rx, ry);
    corners.push([center.lng + dLng, center.lat + dLat]);
  }
  return [corners];
}

function mkFeature(coords: [number, number][][], base: number, height: number, color: string, id: string): Feature {
  return {
    type: "Feature",
    geometry: { type: "Polygon", coordinates: coords },
    properties: { base, height, color, id, kind: "landmark-model" },
  };
}

// Taipei 101 竹節簡化：底盤 42m 寬、每節向外微張、尖塔收細
// 階層由底到頂：base (m), topH (m), halfWidth (m)
const SEGMENTS = [
  // 底盤裙樓
  { base: 0, top: 30, half: 42 },
  // 7 個向外張開的竹節（底窄頂寬、每節 55m 高）
  { base: 30, top: 85, half: 32 },    // 節 1
  { base: 85, top: 140, half: 32.5 },  // 節 2
  { base: 140, top: 195, half: 33 },   // 節 3
  { base: 195, top: 250, half: 33.5 }, // 節 4
  { base: 250, top: 305, half: 34 },   // 節 5
  { base: 305, top: 360, half: 34.5 }, // 節 6
  { base: 360, top: 415, half: 35 },   // 節 7（最高一節）
  // 頂帽
  { base: 415, top: 440, half: 20 },
];

export function taipei101Model(): FeatureCollection {
  const features: Feature[] = [];
  const centerRot = 25;  // 101 塔身實際約旋轉 25 度
  for (let i = 0; i < SEGMENTS.length; i++) {
    const s = SEGMENTS[i];
    const color = i === 0 ? "#6d7a8a" : (i >= 1 && i <= 7) ? "#9ac0d4" : "#c8d8e0";
    features.push(mkFeature(rotatedSquare(TAIPEI_101, s.half, centerRot), s.base, s.top, color, `tp101-seg-${i}`));
  }
  // 尖塔：440m → 508m、寬 4m
  features.push(mkFeature(rotatedSquare(TAIPEI_101, 4, centerRot), 440, 508, "#e8d58a", "tp101-spire"));
  return { type: "FeatureCollection", features };
}

export const TAIPEI_101_CENTER = TAIPEI_101;
