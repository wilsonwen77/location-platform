// 谷歌風地圖樣式：街道 / 衛星 / 混合 3 模式。
// - 街道：OpenStreetMap raster（demo 用、未來替換為專案 PMTiles）。
// - 衛星：ArcGIS World Imagery（公開 REST、無需 API key、支援 CORS）。
// - 混合：衛星底 + OSM 半透明疊（充當路名/地名層）。
import type { StyleSpecification } from "maplibre-gl";
import { landmarksGeoJSON } from "./landmarks";

const OSM_ATTRIB = "© OpenStreetMap contributors";
const ARCGIS_ATTRIB = "Imagery © Esri — World Imagery";
const ARCGIS_STREET_ATTRIB = "Street Map © Esri";

export const streetStyle: StyleSpecification = {
  version: 8,
  sources: {
    arcgis_street: {
      type: "raster",
      tiles: [
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
      ],
      tileSize: 256,
      attribution: ARCGIS_STREET_ATTRIB,
      maxzoom: 19,
    },
  },
  layers: [{ id: "street-base", type: "raster", source: "arcgis_street", minzoom: 0, maxzoom: 19 }],
};

export const satelliteStyle: StyleSpecification = {
  version: 8,
  sources: {
    arcgis_sat: {
      type: "raster",
      tiles: [
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      ],
      tileSize: 256,
      attribution: ARCGIS_ATTRIB,
      maxzoom: 19,
    },
  },
  layers: [{ id: "sat-base", type: "raster", source: "arcgis_sat", minzoom: 0, maxzoom: 19 }],
};

export const hybridStyle: StyleSpecification = {
  version: 8,
  sources: {
    arcgis_sat: {
      type: "raster",
      tiles: [
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
      ],
      tileSize: 256,
      attribution: ARCGIS_ATTRIB,
      maxzoom: 19,
    },
    // 道路/鐵路 vector-like raster overlay（S2-H 增強、把街道疊在衛星上、像 Google Earth 混合）
    arcgis_transport: {
      type: "raster",
      tiles: [
        "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Transportation/MapServer/tile/{z}/{y}/{x}",
      ],
      tileSize: 256,
      attribution: ARCGIS_STREET_ATTRIB,
      maxzoom: 19,
    },
    arcgis_labels: {
      type: "raster",
      tiles: [
        "https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}",
      ],
      tileSize: 256,
      attribution: ARCGIS_STREET_ATTRIB,
      maxzoom: 19,
    },
  },
  layers: [
    { id: "sat-base", type: "raster", source: "arcgis_sat" },
    // 道路疊層半透明、讓衛星影像仍可見但路線清晰
    { id: "transport-overlay", type: "raster", source: "arcgis_transport", paint: { "raster-opacity": 0.85 } },
    { id: "labels-overlay", type: "raster", source: "arcgis_labels" },
  ],
};

// 城市立體：本機 PMTiles（OpenMapTiles schema、planetiler 自建）+ 建築 fill-extrusion。
// 使用前需先 maplibregl.addProtocol("pmtiles", new Protocol().tile)；EmergencyMapShell 模組載入時註冊。
// 建築高度從 render_height 讀（planetiler 預設欄位）；相機 pitch 由呼叫端設 60°。
const OMT_ATTRIB = "© OpenMapTiles © OpenStreetMap contributors";

export function makeCity3dStyle(): StyleSpecification {
  const pmUrl = `pmtiles://${window.location.origin}/basemap/taiwan.pmtiles`;
  const nameExpr: unknown = ["coalesce", ["get", "name:zh-Hant"], ["get", "name:zh"], ["get", "name"], ["get", "name:en"]];
  return {
    version: 8,
    glyphs: `${window.location.origin}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      omt: { type: "vector", url: pmUrl, attribution: OMT_ATTRIB },
      landmarks: { type: "geojson", data: landmarksGeoJSON() as GeoJSON.FeatureCollection },
    },
    light: { anchor: "viewport", color: "#ffffff", intensity: 0.45, position: [1.15, 210, 30] },
    layers: [
      // 底色 Google Maps 風米白
      { id: "bg", type: "background", paint: { "background-color": "#f5f3ee" } },
      { id: "landcover", type: "fill", source: "omt", "source-layer": "landcover", paint: { "fill-color": "#ebebe6", "fill-opacity": 0.8 } },
      { id: "park", type: "fill", source: "omt", "source-layer": "park", paint: { "fill-color": "#c9e8b0", "fill-opacity": 0.8 } },
      { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#a9d6f5" } },
      { id: "waterway", type: "line", source: "omt", "source-layer": "waterway", paint: { "line-color": "#a9d6f5", "line-width": 1.2 } },
      // 道路 6 層：一般 casing/fill → 主幹 casing/fill → 高速 casing/fill（由下往上畫）
      {
        id: "road-casing",
        type: "line",
        source: "omt",
        "source-layer": "transportation",
        filter: ["!", ["in", ["get", "class"], ["literal", ["motorway", "motorway_link", "trunk", "trunk_link", "primary"]]]],
        paint: { "line-color": "#c7c7c7", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.8, 14, 3, 16, 8, 20, 20] },
      },
      {
        id: "road",
        type: "line",
        source: "omt",
        "source-layer": "transportation",
        filter: ["!", ["in", ["get", "class"], ["literal", ["motorway", "motorway_link", "trunk", "trunk_link", "primary"]]]],
        paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.3, 14, 2, 16, 6, 20, 16] },
      },
      // 主幹道（primary + trunk）：淺黃 + 中橘 casing
      {
        id: "road-primary-casing",
        type: "line",
        source: "omt",
        "source-layer": "transportation",
        filter: ["in", ["get", "class"], ["literal", ["primary", "trunk", "trunk_link"]]],
        paint: { "line-color": "#f9ad32", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1.5, 12, 4, 16, 11, 20, 22] },
      },
      {
        id: "road-primary",
        type: "line",
        source: "omt",
        "source-layer": "transportation",
        filter: ["in", ["get", "class"], ["literal", ["primary", "trunk", "trunk_link"]]],
        paint: { "line-color": "#fed574", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 0.8, 12, 2.5, 16, 8, 20, 18] },
      },
      // 高速公路（motorway）：橘黃 + 深橘 casing、最粗
      {
        id: "road-motorway-casing",
        type: "line",
        source: "omt",
        "source-layer": "transportation",
        filter: ["in", ["get", "class"], ["literal", ["motorway", "motorway_link"]]],
        paint: { "line-color": "#f09300", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 1.5, 10, 4, 14, 10, 18, 20, 20, 26] },
      },
      {
        id: "road-motorway",
        type: "line",
        source: "omt",
        "source-layer": "transportation",
        filter: ["in", ["get", "class"], ["literal", ["motorway", "motorway_link"]]],
        paint: { "line-color": "#fcb808", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 0.8, 10, 2.5, 14, 7, 18, 16, 20, 22] },
      },
      { id: "boundary", type: "line", source: "omt", "source-layer": "boundary", filter: ["<=", ["get", "admin_level"], 4], paint: { "line-color": "rgba(90,110,130,0.35)", "line-width": 1, "line-dasharray": [2, 2] } },
      // 2D fallback：當 pitch=0 俯視或 fill-extrusion 不支援時、確保建築至少顯示淺灰輪廓、不變純黑
      {
        id: "building-flat",
        type: "fill",
        source: "omt",
        "source-layer": "building",
        minzoom: 13,
        paint: { "fill-color": "#dde2e8", "fill-outline-color": "#c4cbd4", "fill-antialias": true },
      },
      // 建築立體化（<300m）：planetiler OpenMapTiles schema 的 render_height / render_min_height
      // 2026-12-17 Wilson：景點精緻化只針對重點、金色閾值提高到 300m（避免遍地金色）、其他走一般灰色
      {
        id: "building-3d",
        type: "fill-extrusion",
        source: "omt",
        "source-layer": "building",
        // 2026-12-17 Wilson: 遠端建築逐漸半透明、更遠看不見（zoom 14-16 opacity fade）
        minzoom: 14,
        filter: ["<", ["coalesce", ["get", "render_height"], 10], 300],
        paint: {
          "fill-extrusion-color": ["interpolate", ["linear"], ["get", "render_height"], 0, "#eef1f5", 20, "#dde2e8", 50, "#ccd3dc", 150, "#b2bcc9", 280, "#a0a8b0"],
          "fill-extrusion-height": ["coalesce", ["get", "render_height"], 10],
          "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
          "fill-extrusion-opacity": ["interpolate", ["linear"], ["zoom"], 14, 0, 15, 0.3, 15.5, 0.65, 16, 0.95],
        },
      },
      // 高樓 >=300m：金色強調（台北 101 這種真正的天際線地標、不是所有辦公樓）
      {
        id: "building-3d-highrise",
        type: "fill-extrusion",
        source: "omt",
        "source-layer": "building",
        // 2026-12-17 Wilson: 同 building-3d、zoom 14-16 opacity fade
        minzoom: 14,
        // 2026-12-17 Wilson: 101 基座 polygon (id=11593289652) render_height=508 卻 min_height=0、
        // 會把整個商場基座都拉到 508m。排除「>=400m 且 min_height=0」的異常大 polygon、
        // 讓真正的塔身分段 polygon (min_height > 0) 顯示。
        filter: ["all",
          [">=", ["coalesce", ["get", "render_height"], 10], 300],
          ["!", ["all",
            [">=", ["coalesce", ["get", "render_height"], 10], 400],
            ["==", ["coalesce", ["get", "render_min_height"], 0], 0]
          ]]
        ],
        paint: {
          "fill-extrusion-color": ["interpolate", ["linear"], ["get", "render_height"], 300, "#e6a84a", 400, "#f2c070", 500, "#ffd98c"],
          "fill-extrusion-height": ["coalesce", ["get", "render_height"], 10],
          "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
          "fill-extrusion-opacity": ["interpolate", ["linear"], ["zoom"], 14, 0, 15, 0.35, 15.5, 0.75, 16, 1],
          "fill-extrusion-vertical-gradient": true,
        },
      },
      { id: "place-label", type: "symbol", source: "omt", "source-layer": "place", layout: { "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": ["interpolate", ["linear"], ["zoom"], 6, 11, 12, 16] }, paint: { "text-color": "#1f2d3d", "text-halo-color": "#ffffff", "text-halo-width": 1.6 } },
      { id: "road-label", type: "symbol", source: "omt", "source-layer": "transportation_name", minzoom: 14, layout: { "symbol-placement": "line", "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": 11 }, paint: { "text-color": "#5f6368", "text-halo-color": "#ffffff", "text-halo-width": 1.4 } },
      // 地標金色圓點（補 OSM 建築形狀不像的視覺信號）
      {
        id: "landmark-dot-casing",
        type: "circle",
        source: "landmarks",
        minzoom: 10,
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 5, 14, 9, 18, 14],
          "circle-color": "#b45309",
          "circle-opacity": 0.95,
        },
      },
      {
        id: "landmark-dot",
        type: "circle",
        source: "landmarks",
        minzoom: 10,
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 3, 14, 6, 18, 10],
          "circle-color": "#fde293",
          "circle-stroke-width": 1.5,
          "circle-stroke-color": "#fff",
        },
      },
      // 地標名稱 symbol
      {
        id: "landmark-label",
        type: "symbol",
        source: "landmarks",
        minzoom: 11,
        layout: {
          "text-field": ["coalesce", ["get", "name_zh"], ["get", "name_en"]] as unknown,
          "text-font": ["NotoSans-Regular"],
          "text-size": ["interpolate", ["linear"], ["zoom"], 11, 10, 14, 13, 18, 16],
          "text-anchor": "top",
          "text-offset": [0, 1.0],
          "text-allow-overlap": false,
        },
        paint: { "text-color": "#b45309", "text-halo-color": "#ffffff", "text-halo-width": 2 },
      },
    ] as StyleSpecification["layers"],
  };
}

export const BASEMAP_MODES = ["street", "satellite", "hybrid", "city3d"] as const;
export type BasemapMode = typeof BASEMAP_MODES[number];

export type MapTheme = "light" | "dark";

export function getBasemapStyle(mode: BasemapMode, theme: MapTheme = "light"): StyleSpecification {
  switch (mode) {
    case "satellite": return satelliteStyle;
    case "hybrid": return hybridStyle;
    case "city3d": return theme === "dark" ? makeCity3dDarkStyle() : makeCity3dStyle();
    case "street":
    default: return streetStyle;
  }
}

// 夜間（dark）版本 city3d：仿 Google Maps Night + Mapbox Dark v11 配色、建築高對比可見。
// 關鍵：bg 深、building 比 bg 亮至少 3 階、高樓頂亮（vertical gradient）、>200m 金色強調。
export function makeCity3dDarkStyle(): StyleSpecification {
  const pmUrl = `pmtiles://${window.location.origin}/basemap/taiwan.pmtiles`;
  const nameExpr: unknown = ["coalesce", ["get", "name:zh-Hant"], ["get", "name:zh"], ["get", "name"], ["get", "name:en"]];
  const landmarkNameExpr: unknown = ["coalesce", ["get", "name_zh"], ["get", "name_en"]];
  return {
    version: 8,
    glyphs: `${window.location.origin}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      omt: { type: "vector", url: pmUrl, attribution: OMT_ATTRIB },
      landmarks: { type: "geojson", data: landmarksGeoJSON() as GeoJSON.FeatureCollection },
    },
    light: { anchor: "viewport", color: "#cfd8e6", intensity: 0.55, position: [1.15, 210, 30] },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": "#0f1823" } },
      { id: "landcover", type: "fill", source: "omt", "source-layer": "landcover", paint: { "fill-color": "#1a2432", "fill-opacity": 0.9 } },
      { id: "park", type: "fill", source: "omt", "source-layer": "park", paint: { "fill-color": "#1f3226", "fill-opacity": 0.9 } },
      { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#061322" } },
      { id: "waterway", type: "line", source: "omt", "source-layer": "waterway", paint: { "line-color": "#061322", "line-width": 1 } },
      { id: "road-casing", type: "line", source: "omt", "source-layer": "transportation", paint: { "line-color": "#2b3442", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 1, 16, 8, 20, 18] } },
      { id: "road", type: "line", source: "omt", "source-layer": "transportation", paint: { "line-color": "#5a6578", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.5, 16, 5, 20, 14] } },
      { id: "road-major", type: "line", source: "omt", "source-layer": "transportation", filter: ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary"]]], paint: { "line-color": "#d4a259", "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1.5, 14, 6, 18, 18] } },
      { id: "boundary", type: "line", source: "omt", "source-layer": "boundary", filter: ["<=", ["get", "admin_level"], 4], paint: { "line-color": "rgba(170,180,195,0.3)", "line-width": 1, "line-dasharray": [2, 2] } },
      // 2D fallback for pitch=0 or GPU fallback
      {
        id: "building-flat",
        type: "fill",
        source: "omt",
        "source-layer": "building",
        minzoom: 13,
        paint: { "fill-color": "#3b4a5e", "fill-outline-color": "#556579", "fill-antialias": true },
      },
      // 2026-12-17 Wilson: 一般建築改純灰（去藍調）、zoom 14-16 opacity fade（遠端漸漸看不見）
      {
        id: "building-3d",
        type: "fill-extrusion",
        source: "omt",
        "source-layer": "building",
        minzoom: 14,
        filter: ["<", ["coalesce", ["get", "render_height"], 10], 300],
        paint: {
          "fill-extrusion-color": [
            "interpolate", ["linear"], ["get", "render_height"],
            0, "#666666",
            20, "#7a7a7a",
            50, "#8a8a8a",
            100, "#9d9d9d",
            180, "#b0b0b0",
            280, "#c0c0c0",
          ],
          "fill-extrusion-height": ["coalesce", ["get", "render_height"], 10],
          "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
          "fill-extrusion-opacity": ["interpolate", ["linear"], ["zoom"], 14, 0, 15, 0.3, 15.5, 0.65, 16, 0.95],
        },
      },
      // 高樓 >=300m：金色強調（台北 101 這種真正的天際線地標、不是所有辦公樓）
      {
        id: "building-3d-highrise",
        type: "fill-extrusion",
        source: "omt",
        "source-layer": "building",
        // 2026-12-17 Wilson: zoom 14-16 opacity fade
        minzoom: 14,
        // 同 light-theme：排除 101 錯誤的 508m-from-ground polygon
        filter: ["all",
          [">=", ["coalesce", ["get", "render_height"], 10], 300],
          ["!", ["all",
            [">=", ["coalesce", ["get", "render_height"], 10], 400],
            ["==", ["coalesce", ["get", "render_min_height"], 0], 0]
          ]]
        ],
        paint: {
          "fill-extrusion-color": [
            "interpolate", ["linear"], ["get", "render_height"],
            300, "#d4a259",
            400, "#f0c070",
            500, "#ffda8c",
          ],
          "fill-extrusion-height": ["coalesce", ["get", "render_height"], 10],
          "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0],
          "fill-extrusion-opacity": ["interpolate", ["linear"], ["zoom"], 14, 0, 15, 0.35, 15.5, 0.75, 16, 1],
          "fill-extrusion-vertical-gradient": true,
        },
      },
      { id: "place-label", type: "symbol", source: "omt", "source-layer": "place", layout: { "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": ["interpolate", ["linear"], ["zoom"], 6, 11, 12, 16] }, paint: { "text-color": "#e8edf4", "text-halo-color": "#0f1823", "text-halo-width": 1.8 } },
      { id: "road-label", type: "symbol", source: "omt", "source-layer": "transportation_name", minzoom: 14, layout: { "symbol-placement": "line", "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": 11 }, paint: { "text-color": "#b5c0cf", "text-halo-color": "#0f1823", "text-halo-width": 1.6 } },
      // 地標金色圓點（dark 版、更亮）
      {
        id: "landmark-dot-casing",
        type: "circle",
        source: "landmarks",
        minzoom: 10,
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 5, 14, 9, 18, 14],
          "circle-color": "#1a1208",
          "circle-opacity": 0.95,
        },
      },
      {
        id: "landmark-dot",
        type: "circle",
        source: "landmarks",
        minzoom: 10,
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 3, 14, 6, 18, 10],
          "circle-color": "#ffd98c",
          "circle-stroke-width": 1.5,
          "circle-stroke-color": "#fff3d6",
        },
      },
      // 地標名稱 symbol：101/市府/中正紀念堂等（五都共 19 個）
      {
        id: "landmark-label",
        type: "symbol",
        source: "landmarks",
        minzoom: 11,
        layout: {
          "text-field": landmarkNameExpr,
          "text-font": ["NotoSans-Regular"],
          "text-size": ["interpolate", ["linear"], ["zoom"], 11, 10, 14, 13, 18, 16],
          "text-anchor": "top",
          "text-offset": [0, 1.0],
          "text-allow-overlap": false,
        },
        paint: { "text-color": "#ffe2a0", "text-halo-color": "#0f1823", "text-halo-width": 2 },
      },
    ] as StyleSpecification["layers"],
  };
}

// 相機建議（供 EmergencyMapShell 切換 basemap 時套用）
export const BASEMAP_CAMERA: Record<BasemapMode, { pitch: number; bearing: number }> = {
  street:   { pitch: 0,  bearing: 0 },
  satellite:{ pitch: 0,  bearing: 0 },
  hybrid:   { pitch: 0,  bearing: 0 },
  city3d:   { pitch: 60, bearing: -17 },
};

// 向後相容的 record（既有程式碼可能用）
export const basemapStyles: Record<BasemapMode, StyleSpecification> = {
  street: streetStyle,
  satellite: satelliteStyle,
  hybrid: hybridStyle,
  // city3d 走 getBasemapStyle 動態建；提供同步空殼避免引用錯（真正使用請用 getBasemapStyle）。
  get city3d() { return makeCity3dStyle(); },
};
