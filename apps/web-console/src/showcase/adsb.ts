// OpenSky Network 公益航空追蹤 API（免費匿名、有 CORS、全球覆蓋）。
// Endpoint: opensky-network.org/api/states/all?lamin=&lamax=&lomin=&lomax=
// 匿名用速率限制較嚴（每分鐘數次）；每 15s 輪詢一次、不要更快。
// 原本計畫用 adsb.lol（CC0 更開放）、但 api.adsb.lol 沒 CORS header、瀏覽器直接呼叫被擋。

export interface Flight {
  hex: string;            // ICAO 24-bit hex（唯一識別）
  flight?: string;        // callsign（航班號、如 "CAL123"）
  type?: string;          // 機型（如 "B773"）
  reg?: string;           // 註冊號（如 "B-18001"）
  lat: number;
  lon: number;
  altFt: number;          // 氣壓高度（feet）
  speedKnots: number;     // 地速（knots）
  trackDeg: number;       // 航向（degrees, 0=北）
}

// OpenSky state vector 陣列欄位（index 定義、順序固定）
// 參考：https://openskynetwork.github.io/opensky-api/rest.html#response
type OpenSkyState = [
  string,        // 0 icao24
  string | null, // 1 callsign
  string,        // 2 origin_country
  number | null, // 3 time_position
  number,        // 4 last_contact
  number | null, // 5 longitude
  number | null, // 6 latitude
  number | null, // 7 baro_altitude (meters)
  boolean,       // 8 on_ground
  number | null, // 9 velocity (m/s)
  number | null, // 10 true_track (deg)
  // ...其餘略
];

// lat/lon 轉 bbox：中心 ± (distNm * 1.852 km) / 111 km per deg (lat)
export async function fetchFlightsNear(lat: number, lon: number, distNm = 150): Promise<Flight[]> {
  const kmDist = distNm * 1.852;
  const dLat = kmDist / 111;
  const dLon = kmDist / (111 * Math.cos(lat * Math.PI / 180));
  const bbox = {
    lamin: lat - dLat,
    lamax: lat + dLat,
    lomin: lon - dLon,
    lomax: lon + dLon,
  };
  // vite dev proxy: /api/opensky → https://opensky-network.org/api（避開 CORS）
  const url = `/api/opensky/states/all?lamin=${bbox.lamin}&lomin=${bbox.lomin}&lamax=${bbox.lamax}&lomax=${bbox.lomax}`;
  const r = await fetch(url, { headers: { "Accept": "application/json" } });
  if (!r.ok) throw new Error(`OpenSky HTTP ${r.status}`);
  const data = await r.json() as { states?: OpenSkyState[] };
  const list = data.states ?? [];
  return list
    .filter((s): s is OpenSkyState => s[5] !== null && s[6] !== null && !s[8])
    .map((s) => ({
      hex: s[0],
      flight: s[1]?.trim() || undefined,
      type: undefined,  // OpenSky 不給機型
      reg: undefined,   // OpenSky 不直接給、要另查
      lat: s[6]!,
      lon: s[5]!,
      altFt: s[7] != null ? Math.round(s[7] * 3.28084) : 0,  // m → ft
      speedKnots: s[9] != null ? Math.round(s[9] * 1.94384) : 0,  // m/s → kt
      trackDeg: s[10] ?? 0,
    }));
}

export function flightsToGeoJSON(flights: Flight[]): GeoJSON.FeatureCollection {
  return {
    type: "FeatureCollection",
    features: flights.map((f) => ({
      type: "Feature",
      properties: {
        hex: f.hex,
        flight: f.flight ?? "",
        type: f.type ?? "",
        reg: f.reg ?? "",
        altFt: f.altFt,
        speedKnots: f.speedKnots,
        trackDeg: f.trackDeg,
      },
      geometry: { type: "Point", coordinates: [f.lon, f.lat] },
    })),
  };
}
