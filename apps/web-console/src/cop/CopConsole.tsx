import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import maplibregl, { type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { Protocol } from "pmtiles";

// 註冊 pmtiles 協定（自架向量底圖）；一次即可。
maplibregl.addProtocol("pmtiles", new Protocol().tile);
import { CopApi, CopApiProblem } from "./api";
import {
  geoPositions, indoorFloorIds, indoorPositions, positionCoordinateLabel, positionDisplayState, positionIsStale, qualityColor, qualityLabel, type LivePosition, type LatestPositions,
} from "./model";
import { SHELTER_COLORS, SHELTER_LABELS } from "./shelters";
import { SAMPLE_DEPLOYMENT, SAMPLE_PLANNED, ASSET_META, ASSET_KINDS, routePosition, type AssetKind } from "./deployment";
import { classifyCsvRows, inspectCsvKey, parseCsv, requireCsvColumns, serializeCsv, type CsvKeyInspection, type CsvRow, type CsvRowClassification } from "../shared/csv";
import { FloorPlan2D } from "./FloorPlan2D";
import type { IndoorFloorGeometry } from "./model";

const POLL_MS = 10_000; // 規格 05 W02：WebSocket 未上線前以 10 秒輪詢備援

// 自架向量底圖：PMTiles（台灣＋外島，planetiler 從原始 OSM 自建、OpenMapTiles schema、多語已烘入）。
// 字型：中日韓字以 localIdeographFontFamily 用系統字型渲染（免下載巨大字型包）；拉丁字用本地 glyph PBF。
// 重要：/fonts 必須對「每個」範圍都回傳合法 glyph PBF。缺檔時 dev/靜態站會以 HTML 回退，
// maplibre worker 把 HTML 當 protobuf 解析會丟「Unimplemented type: 4」並讓整塊磚 errored（底圖全白）。
// 故所有範圍都備妥檔案：有真實字的用真實 glyph，其餘放合法空 glyph 佔位（見 scripts/gen-empty-glyphs）。
function buildBaseStyle(): StyleSpecification {
  const pmUrl = `pmtiles://${window.location.origin}/basemap/taiwan.pmtiles`;
  const nameExpr: unknown = ["coalesce", ["get", "name:zh-Hant"], ["get", "name:zh"], ["get", "name"], ["get", "name:en"]];
  return {
    version: 8,
    glyphs: `${window.location.origin}/fonts/{fontstack}/{range}.pbf`,
    sources: {
      omt: { type: "vector", url: pmUrl, attribution: "© OpenMapTiles © OpenStreetMap contributors" },
    },
    layers: [
      // 暗色戰術底圖（科技感 HUD 風）：深底＋青綠路網＋亮字深描邊，讓定位點/避難所/熱力跳出。
      { id: "bg", type: "background", paint: { "background-color": "#070b11" } },
      { id: "landcover", type: "fill", source: "omt", "source-layer": "landcover", paint: { "fill-color": "#0c141d", "fill-opacity": 0.6 } },
      { id: "park", type: "fill", source: "omt", "source-layer": "park", paint: { "fill-color": "#0d1a18", "fill-opacity": 0.6 } },
      { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#0a1f2e" } },
      { id: "waterway", type: "line", source: "omt", "source-layer": "waterway", paint: { "line-color": "#143b52", "line-width": 1 } },
      { id: "building", type: "fill", source: "omt", "source-layer": "building", minzoom: 13, paint: { "fill-color": "#111b27", "fill-opacity": 0.8 } },
      { id: "road", type: "line", source: "omt", "source-layer": "transportation", paint: { "line-color": "#17293a", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 0.5, 14, 2, 18, 8] } },
      { id: "road-major", type: "line", source: "omt", "source-layer": "transportation", filter: ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary"]]], paint: { "line-color": "#185563", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 1, 14, 4, 18, 14] } },
      { id: "boundary", type: "line", source: "omt", "source-layer": "boundary", filter: ["<=", ["get", "admin_level"], 4], paint: { "line-color": "rgba(0,194,224,0.35)", "line-width": 1, "line-dasharray": [2, 2] } },
      { id: "place-label", type: "symbol", source: "omt", "source-layer": "place", layout: { "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": ["interpolate", ["linear"], ["zoom"], 6, 11, 12, 16] }, paint: { "text-color": "#cfe3ee", "text-halo-color": "#05101a", "text-halo-width": 1.6 } },
      { id: "road-label", type: "symbol", source: "omt", "source-layer": "transportation_name", minzoom: 13, layout: { "symbol-placement": "line", "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": 11 }, paint: { "text-color": "#8aa0b0", "text-halo-color": "#05101a", "text-halo-width": 1.4 } },
    ] as StyleSpecification["layers"],
  };
}

interface Props {
  token: string;
  siteIds: string[];
}

// 兩點直線距離（公尺）；最近避難所用。
function haversineMeters(aLng: number, aLat: number, bLng: number, bLat: number): number {
  const R = 6371000;
  const toRad = (d: number) => (d * Math.PI) / 180;
  const dLat = toRad(bLat - aLat);
  const dLng = toRad(bLng - aLng);
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(aLat)) * Math.cos(toRad(bLat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
}
function fmtDist(m: number): string {
  return m < 1000 ? `${Math.round(m)} 公尺` : `${(m / 1000).toFixed(m < 10000 ? 1 : 0)} 公里`;
}

type ShelterPt = { lng: number; lat: number; name: string; district?: string; capacity?: number };

export function CopConsole({ token, siteIds }: Props) {
  const api = useMemo(() => new CopApi(token), [token]);
  const [siteId, setSiteId] = useState<string>(siteIds[0] ?? "");
  const [data, setData] = useState<LatestPositions | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<LivePosition | null>(null);
  const [selectedFloorId, setSelectedFloorId] = useState("");
  const [floorGeometry, setFloorGeometry] = useState<IndoorFloorGeometry | null>(null);
  const [floorGeometryError, setFloorGeometryError] = useState<string | null>(null);
  const [mode, setMode] = useState<"2d" | "3d">("2d");
  const [showShelters, setShowShelters] = useState(true);
  const [showDeployment, setShowDeployment] = useState(true);
  const [kindFilter, setKindFilter] = useState<Set<AssetKind>>(new Set(ASSET_KINDS));
  const deployRef = useRef<maplibregl.Marker[]>([]);
  const [playing, setPlaying] = useState(false);
  const [simStep, setSimStep] = useState(0);
  const [showPlanned, setShowPlanned] = useState(false);
  const plannedRef = useRef<maplibregl.Marker[]>([]);
  const [alertOn, setAlertOn] = useState(false);
  const [nearestMode, setNearestMode] = useState(false);
  const [nearestList, setNearestList] = useState<{ name: string; dist: number; district?: string; capacity?: number }[]>([]);
  const shelterPtsRef = useRef<ShelterPt[]>([]);
  const nearestOriginRef = useRef<maplibregl.Marker | null>(null);
  const lockRef = useRef<maplibregl.Marker | null>(null);
  const allSheltersRef = useRef<GeoJSON.Feature[]>([]);
  const [districts, setDistricts] = useState<string[]>([]);
  const [districtFilter, setDistrictFilter] = useState<string>("");
  const [shelterStats, setShelterStats] = useState<{ count: number; capacity: number }>({ count: 0, capacity: 0 });
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<{ name: string; address: string; district: string; capacity?: number; lng: number; lat: number }[]>([]);
  const [shelterView, setShelterView] = useState<"cluster" | "heat">("cluster");
  const [now, setNow] = useState<Date>(() => new Date()); // HUD 即時時鐘
  const [importPreview, setImportPreview] = useState<CsvRow[] | null>(null);
  const [importInspection, setImportInspection] = useState<CsvKeyInspection | null>(null);
  const [importClassification, setImportClassification] = useState<CsvRowClassification | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const importInputRef = useRef<HTMLInputElement | null>(null);

  // HUD 時鐘每秒更新
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  const mapContainer = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const fittedRef = useRef(false);

  // 初始化地圖一次
  useEffect(() => {
    if (!mapContainer.current || mapRef.current) return;
    const map = new maplibregl.Map({
      container: mapContainer.current,
      style: buildBaseStyle(),
      center: [121.5, 25.03],
      zoom: 11,
      localIdeographFontFamily: "sans-serif", // CJK 用系統字型渲染，免下載中文字型包
    });
    map.addControl(new maplibregl.NavigationControl({}), "top-right");
    mapRef.current = map;
    // 容器尺寸在模組切換/捲動後才定下來；用 ResizeObserver 讓地圖重繪，避免「載入時白底圖」。
    const ro = new ResizeObserver(() => mapRef.current?.resize());
    ro.observe(mapContainer.current);
    map.once("load", () => map.resize());
    return () => { ro.disconnect(); map.remove(); mapRef.current = null; };
  }, []);

  // 載入最新位置＋10 秒輪詢
  useEffect(() => {
    if (!siteId) return;
    let alive = true;
    fittedRef.current = false;
    async function load() {
      setLoading(true);
      try {
        const res = await api.latestPositions(siteId);
        if (alive) { setData(res); setError(null); }
      } catch (e) {
        if (alive) setError(e instanceof CopApiProblem ? `${e.code}：${e.message}` : "無法取得位置");
      } finally {
        if (alive) setLoading(false);
      }
    }
    load();
    const t = setInterval(load, POLL_MS);
    return () => { alive = false; clearInterval(t); };
  }, [api, siteId]);

  // 位置更新→重畫 marker（規格 05 W02：stale 灰；點擊開摘要卡）
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !data || mode !== "2d") return;
    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];
    const pts = geoPositions(data.items);
    const now = Date.now();
    for (const p of pts) {
      const stale = positionIsStale(p, now);
      const el = document.createElement("button");
      el.className = "cop-marker";
      el.style.cssText =
        `width:16px;height:16px;border-radius:50%;border:2px solid #fff;cursor:pointer;` +
        `background:${stale ? "#9ca3af" : qualityColor(p.qualityBand)};` +
        `box-shadow:0 0 0 2px rgba(0,0,0,.15)`;
      el.title = p.assetId;
      el.onclick = () => setSelected(p);
      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([p.longitude as number, p.latitude as number])
        .addTo(map);
      markersRef.current.push(marker);
    }
    if (!fittedRef.current && pts.length > 0) {
      const b = new maplibregl.LngLatBounds();
      pts.forEach((p) => b.extend([p.longitude as number, p.latitude as number]));
      map.fitBounds(b, { padding: 60, maxZoom: 17, duration: 400 });
      fittedRef.current = true;
    }
  }, [data, mode]);

  // 依行政區篩選把避難所資料灌入叢集來源，並更新「處數／可容納人數」統計。
  const applyShelterData = useCallback((filter: string) => {
    const map = mapRef.current;
    const src = map?.getSource("shelters") as maplibregl.GeoJSONSource | undefined;
    const feats = allSheltersRef.current;
    if (!src || !feats.length) return;
    const filtered = filter
      ? feats.filter((f) => (f.properties as { district?: string } | null)?.district === filter)
      : feats;
    const fc: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: filtered };
    src.setData(fc);
    const heat = map?.getSource("shelters-heat") as maplibregl.GeoJSONSource | undefined;
    heat?.setData(fc); // 熱力圖用同一批（未叢集）資料
    const capacity = filtered.reduce((sum, f) => sum + (Number((f.properties as { capacity?: number } | null)?.capacity) || 0), 0);
    setShelterStats({ count: filtered.length, capacity });
  }, []);

  // HUD 目標鎖定：在指定座標放一個旋轉十字準星（選中定位/搜尋定位時）。
  const lockTarget = useCallback((lng: number, lat: number) => {
    const map = mapRef.current;
    if (!map) return;
    if (!lockRef.current) {
      const el = document.createElement("div");
      el.className = "cop-lock";
      el.innerHTML = "<i></i>";
      lockRef.current = new maplibregl.Marker({ element: el });
    }
    lockRef.current.setLngLat([lng, lat]).addTo(map);
  }, []);
  const clearLock = useCallback(() => { lockRef.current?.remove(); }, []);

  // 依名稱/地址搜尋避難所（全量比對，取前 10 筆）。
  const runSearch = useCallback((q: string) => {
    setSearchQuery(q);
    const key = q.trim();
    if (!key) { setSearchResults([]); return; }
    const hits: typeof searchResults = [];
    for (const f of allSheltersRef.current) {
      const p = (f.properties ?? {}) as { name?: string; address?: string; district?: string; capacity?: number };
      if ((p.name ?? "").includes(key) || (p.address ?? "").includes(key)) {
        const c = (f.geometry as GeoJSON.Point).coordinates;
        const lng = c[0];
        const lat = c[1];
        if (typeof lng !== "number" || typeof lat !== "number") continue;
        hits.push({ name: p.name ?? "", address: p.address ?? "", district: p.district ?? "", capacity: p.capacity, lng, lat });
        if (hits.length >= 10) break;
      }
    }
    setSearchResults(hits);
  }, []);

  // 定位到某避難所：飛過去並開彈窗。
  const focusShelter = useCallback((s: { name: string; address: string; district: string; capacity?: number; lng: number; lat: number }) => {
    const map = mapRef.current;
    if (!map) return;
    map.flyTo({ center: [s.lng, s.lat], zoom: 17 });
    lockTarget(s.lng, s.lat); // HUD 目標鎖定準星
    const cap = s.capacity != null && !Number.isNaN(Number(s.capacity)) ? `｜容納 ${s.capacity} 人` : "";
    new maplibregl.Popup({ offset: 10 })
      .setLngLat([s.lng, s.lat])
      .setHTML(`<strong>${SHELTER_LABELS.air_raid}</strong>｜${s.name}${cap}<br/><small>${s.district}</small><br/><small>${s.address}</small>`)
      .addTo(map);
  }, [lockTarget]);

  // 選中定位點 → HUD 目標鎖定準星；取消選取即移除。
  useEffect(() => {
    if (selected && selected.longitude != null && selected.latitude != null) lockTarget(selected.longitude, selected.latitude);
    else clearLock();
  }, [selected, lockTarget, clearLock]);

  // 防護圖層：真實避難所（臺北市警察局 防空避難設備位置，data.taipei，6052 點）。
  // 用 GeoJSON + 叢集(clustering)：低倍率聚成帶數字的叢集圓，放大才散開為單點——
  // 6000 多點直接畫會擠成一團不好用；叢集後才實用，效能也遠勝 DOM marker。
  const SHELTER_LAYERS = ["shelters-clusters", "shelters-cluster-count", "shelters-point"];
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const SRC = "shelters";
    const addLayer = () => {
      if (map.getSource(SRC)) return;
      map.addSource(SRC, {
        type: "geojson",
        data: { type: "FeatureCollection", features: [] }, // 由 applyShelterData() 依行政區篩選灌入
        cluster: true, clusterMaxZoom: 14, clusterRadius: 50,
      });
      // 叢集圓（大小/顏色隨點數）
      map.addLayer({
        id: "shelters-clusters", type: "circle", source: SRC, filter: ["has", "point_count"],
        paint: {
          "circle-color": ["step", ["get", "point_count"], "#5b8def", 50, "#3f6fd6", 200, "#274fa6"],
          "circle-radius": ["step", ["get", "point_count"], 14, 50, 20, 200, 28],
          "circle-opacity": 0.85, "circle-stroke-color": "#ffffff", "circle-stroke-width": 1.5,
        },
      });
      // 叢集上的數字
      map.addLayer({
        id: "shelters-cluster-count", type: "symbol", source: SRC, filter: ["has", "point_count"],
        layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": ["NotoSans-Regular"], "text-size": 12 },
        paint: { "text-color": "#ffffff" },
      });
      // 散開後的單點
      map.addLayer({
        id: "shelters-point", type: "circle", source: SRC, filter: ["!", ["has", "point_count"]],
        paint: {
          "circle-color": SHELTER_COLORS.air_raid,
          "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 3.5, 17, 8],
          "circle-stroke-color": "#ffffff", "circle-stroke-width": 1, "circle-opacity": 0.9,
        },
      });
      // 容量熱力圖：不叢集的同批資料，依容納人數加權；與叢集view互斥（由可見性切換）。
      if (!map.getSource("shelters-heat")) {
        map.addSource("shelters-heat", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        map.addLayer({
          id: "shelters-heatmap", type: "heatmap", source: "shelters-heat",
          layout: { visibility: "none" },
          paint: {
            "heatmap-weight": ["interpolate", ["linear"], ["coalesce", ["get", "capacity"], 0], 0, 0.15, 1000, 0.4, 5000, 0.8, 10000, 1],
            "heatmap-intensity": ["interpolate", ["linear"], ["zoom"], 9, 1, 15, 2.2],
            "heatmap-radius": ["interpolate", ["linear"], ["zoom"], 9, 16, 13, 30, 16, 48],
            "heatmap-opacity": ["interpolate", ["linear"], ["zoom"], 9, 0.9, 16, 0.72],
            "heatmap-color": ["interpolate", ["linear"], ["heatmap-density"],
              0, "rgba(0,0,255,0)", 0.15, "#1b64c7", 0.35, "#17b36a", 0.55, "#eaff3a", 0.78, "#ff9e2c", 1, "#ff3b2e"],
          },
        });
      }
      // 點叢集 → 放大展開
      map.on("click", "shelters-clusters", (e) => {
        const f = map.queryRenderedFeatures(e.point, { layers: ["shelters-clusters"] })[0];
        if (!f) return;
        const clusterId = f?.properties?.cluster_id;
        const src = map.getSource(SRC) as maplibregl.GeoJSONSource;
        if (clusterId == null || !src?.getClusterExpansionZoom) return;
        src.getClusterExpansionZoom(clusterId).then((zoom) => {
          map.easeTo({ center: (f.geometry as GeoJSON.Point).coordinates as [number, number], zoom });
        }).catch(() => { /* ignore */ });
      });
      // 點單一避難所 → 真實資料彈窗
      map.on("click", "shelters-point", (e) => {
        const f = e.features?.[0];
        if (!f) return;
        const p = f.properties as { name?: string; type?: string; district?: string; address?: string; capacity?: number };
        const cap = p.capacity != null && !Number.isNaN(Number(p.capacity)) ? `｜容納 ${p.capacity} 人` : "";
        const html =
          `<strong>${SHELTER_LABELS.air_raid}</strong>｜${p.name ?? ""}${cap}<br/>` +
          `<small>${p.district ?? ""}｜${p.type ?? ""}</small><br/><small>${p.address ?? ""}</small>`;
        new maplibregl.Popup({ offset: 10 })
          .setLngLat((f.geometry as GeoJSON.Point).coordinates as [number, number])
          .setHTML(html).addTo(map);
      });
      for (const id of ["shelters-clusters", "shelters-point"]) {
        map.on("mouseenter", id, () => { map.getCanvas().style.cursor = "pointer"; });
        map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; });
      }
    };
    const run = () => { addLayer(); applyShelterData(""); };
    if (map.isStyleLoaded()) run(); else map.once("load", run);
  }, [applyShelterData]);

  // 避難所圖層顯示切換（防護圖層勾選框 + 僅 2D + 叢集/熱力圖 view 互斥）
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const apply = () => {
      const base = showShelters && mode === "2d";
      const setVis = (id: string, on: boolean) => { if (map.getLayer(id)) map.setLayoutProperty(id, "visibility", on ? "visible" : "none"); };
      for (const id of SHELTER_LAYERS) setVis(id, base && shelterView === "cluster");
      setVis("shelters-heatmap", base && shelterView === "heat");
    };
    if (map.isStyleLoaded()) apply(); else map.once("load", apply);
  }, [showShelters, mode, shelterView]);

  // 載入避難所原始資料一次：供最近避難所計算、行政區篩選與統計、灌入地圖來源。
  useEffect(() => {
    let alive = true;
    fetch(`${window.location.origin}/data/taipei-shelters.geojson`)
      .then((r) => r.json())
      .then((fc: GeoJSON.FeatureCollection) => {
        if (!alive) return;
        const feats = fc.features ?? [];
        allSheltersRef.current = feats;
        shelterPtsRef.current = feats.flatMap((f) => {
          const c = (f.geometry as GeoJSON.Point).coordinates;
          const lng = c[0];
          const lat = c[1];
          if (typeof lng !== "number" || typeof lat !== "number") return [];
          const p = (f.properties ?? {}) as { name?: string; district?: string; capacity?: number };
          return [{ lng, lat, name: p.name ?? "", district: p.district, capacity: p.capacity }];
        });
        const uniq = [...new Set(feats.map((f) => (f.properties as { district?: string } | null)?.district).filter((d): d is string => !!d))].sort();
        setDistricts(uniq);
        applyShelterData(""); // 初次全量灌入＋統計
      })
      .catch(() => { /* 保留空陣列，功能降級不致命 */ });
    return () => { alive = false; };
  }, [applyShelterData]);

  // 行政區篩選改變時重新灌入並更新統計。
  useEffect(() => { applyShelterData(districtFilter); }, [districtFilter, applyShelterData]);

  // 最近避難所：開啟後點地圖任一處 → 標出最近 3 個避難所與直線距離。
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const NSRC = "nearest";
    const ensure = () => {
      if (map.getSource(NSRC)) return;
      map.addSource(NSRC, { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({
        id: "nearest-line", type: "line", source: NSRC, filter: ["==", ["geometry-type"], "LineString"],
        paint: { "line-color": "#e4572e", "line-width": 2, "line-dasharray": [2, 1] },
      });
      map.addLayer({
        id: "nearest-pt", type: "circle", source: NSRC, filter: ["==", ["geometry-type"], "Point"],
        paint: { "circle-color": "#e4572e", "circle-radius": 6, "circle-stroke-color": "#ffffff", "circle-stroke-width": 2 },
      });
    };
    const onClick = (e: maplibregl.MapMouseEvent) => {
      if (!nearestMode) return;
      const pts = shelterPtsRef.current;
      if (!pts.length) return;
      const { lng, lat } = e.lngLat;
      const scored = pts
        .map((p) => ({ p, dist: haversineMeters(lng, lat, p.lng, p.lat) }))
        .sort((a, b) => a.dist - b.dist).slice(0, 3);
      setNearestList(scored.map(({ p, dist }) => ({ name: p.name, dist, district: p.district, capacity: p.capacity })));
      if (map.isStyleLoaded()) ensure(); else return;
      const feats: GeoJSON.Feature[] = [];
      for (const { p } of scored) {
        feats.push({ type: "Feature", geometry: { type: "LineString", coordinates: [[lng, lat], [p.lng, p.lat]] }, properties: {} });
        feats.push({ type: "Feature", geometry: { type: "Point", coordinates: [p.lng, p.lat] }, properties: { name: p.name } });
      }
      (map.getSource(NSRC) as maplibregl.GeoJSONSource).setData({ type: "FeatureCollection", features: feats });
      // 起點標記（你所在/所選位置）
      if (!nearestOriginRef.current) {
        const el = document.createElement("div");
        el.textContent = "📍";
        el.style.cssText = "font-size:22px;line-height:22px;transform:translateY(-4px)";
        nearestOriginRef.current = new maplibregl.Marker({ element: el, anchor: "bottom" });
      }
      nearestOriginRef.current.setLngLat([lng, lat]).addTo(map);
    };
    map.on("click", onClick);
    map.getCanvas().style.cursor = nearestMode ? "crosshair" : "";
    return () => {
      map.off("click", onClick);
      if (map.getCanvas()) map.getCanvas().style.cursor = "";
    };
  }, [nearestMode]);

  // 關閉最近避難所模式時清除標示
  useEffect(() => {
    if (nearestMode) return;
    const map = mapRef.current;
    setNearestList([]);
    nearestOriginRef.current?.remove();
    if (map?.getSource("nearest")) (map.getSource("nearest") as maplibregl.GeoJSONSource).setData({ type: "FeatureCollection", features: [] });
  }, [nearestMode]);

  // 佈置層：自方資產 marker（emoji pill，依類型；受類型篩選）
  useEffect(() => {
    const map = mapRef.current;
    if (!map || mode !== "2d") return;
    deployRef.current.forEach((m) => m.remove());
    deployRef.current = [];
    if (!showDeployment) return;
    for (const a of SAMPLE_DEPLOYMENT) {
      if (!kindFilter.has(a.kind)) continue;
      const meta = ASSET_META[a.kind];
      const el = document.createElement("button");
      el.className = "cop-asset";
      el.style.cssText = `border-color:${meta.color}`;
      el.textContent = meta.glyph;
      el.title = `${meta.label}｜${a.name}`;
      const pos: [number, number] = a.route ? routePosition(a.route, simStep) : [a.lng, a.lat];
      const marker = new maplibregl.Marker({ element: el })
        .setLngLat(pos)
        .setPopup(new maplibregl.Popup({ offset: 12 }).setText(`${meta.label}｜${a.name}`))
        .addTo(map);
      deployRef.current.push(marker);
    }
  }, [showDeployment, kindFilter, mode, data, simStep]);

  // 移動模擬播放：遞增 simStep（浮點，routePosition 來回插值）
  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => setSimStep((s) => s + 0.06), 100);
    return () => clearInterval(t);
  }, [playing]);

  // 未來配置層：規劃佈署（半透明虛線，供審視）
  useEffect(() => {
    const map = mapRef.current;
    if (!map || mode !== "2d") return;
    plannedRef.current.forEach((m) => m.remove());
    plannedRef.current = [];
    if (!showPlanned) return;
    for (const a of SAMPLE_PLANNED) {
      const meta = ASSET_META[a.kind];
      const el = document.createElement("button");
      el.className = "cop-planned";
      el.style.cssText = `border-color:${meta.color};color:${meta.color}`;
      el.textContent = meta.glyph;
      el.title = `規劃｜${meta.label}｜${a.name}`;
      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([a.lng, a.lat])
        .setPopup(new maplibregl.Popup({ offset: 12 }).setText(a.name))
        .addTo(map);
      plannedRef.current.push(marker);
    }
  }, [showPlanned, mode, data]);

  function toggleKind(k: AssetKind) {
    setKindFilter((prev) => {
      const next = new Set(prev);
      if (next.has(k)) next.delete(k); else next.add(k);
      return next;
    });
  }

  const geo = data ? geoPositions(data.items) : [];
  const indoor = data ? data.items.filter((p) => positionDisplayState(p) === "indoor") : [];
  const indoorFloors = data ? indoorFloorIds(data.items) : [];
  const selectedFloorPositions = selectedFloorId ? indoorPositions(indoor, selectedFloorId) : [];
  useEffect(() => {
    if (!indoorFloors.includes(selectedFloorId)) setSelectedFloorId(indoorFloors[0] ?? "");
  }, [indoorFloors.join("|"), selectedFloorId]);

  useEffect(() => {
    if (!siteId || !selectedFloorId) { setFloorGeometry(null); setFloorGeometryError(null); return; }
    let alive = true;
    api.floorGeometry(siteId, selectedFloorId)
      .then((geometry) => { if (alive) { setFloorGeometry(geometry); setFloorGeometryError(null); } })
      .catch((e) => { if (alive) { setFloorGeometry(null); setFloorGeometryError(e instanceof CopApiProblem ? e.message : "樓層平面資料無法取得"); } });
    return () => { alive = false; };
  }, [api, siteId, selectedFloorId]);

  function exportPositions() {
    if (!data || data.items.length === 0) return;
    const rows = data.items.map((p) => ({
      id: p.id, asset_id: p.assetId, estimated_at: p.estimatedAt, source_type: p.sourceType,
      latitude: p.latitude, longitude: p.longitude, floor_id: p.floorId,
      local_x: p.localX, local_y: p.localY, zone_id: p.zoneId,
      accuracy_m: p.accuracyM, quality_score: p.qualityScore, quality_band: p.qualityBand,
      simulated: p.simulated,
    }));
    const blob = new Blob(["\uFEFF", serializeCsv(rows)], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `positions-${siteId}-${new Date().toISOString().slice(0, 10)}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  }

  async function previewImport(file: File | undefined) {
    if (!file) return;
    try {
      const rows = parseCsv(await file.text());
      requireCsvColumns(rows, ["asset_id", "estimated_at"]);
      setImportPreview(rows);
      setImportInspection(inspectCsvKey(rows, "asset_id"));
      setImportClassification(classifyCsvRows(rows, "asset_id", new Set(data?.items.map((item) => item.assetId) ?? [])));
      setImportError(null);
    } catch (e) {
      setImportPreview(null);
      setImportInspection(null);
      setImportClassification(null);
      setImportError(e instanceof Error ? e.message : "CSV 格式錯誤");
    }
  }
  const counts = {
    total: data?.items.length ?? 0,
    onMap: geo.length,
    indoor: (data?.items ?? []).filter((p) => positionDisplayState(p) === "indoor").length,
    stale: (data?.items ?? []).filter((p) => positionDisplayState(p) === "stale").length,
    unknown: (data?.items ?? []).filter((p) => positionDisplayState(p) === "unknown").length,
  };

  return (
    <section className="cop-console">
      <header className="cop-head">
        <div>
          <h2>區域防護地圖</h2>
          <p className="cop-sub">即時態勢感知＋防護圖層（防空避難室／颱風水災應變機構／避難場域）。2D 為定位真相；3D 實景為衍生視圖。</p>
        </div>
        <div className="cop-controls">
          <div className="cop-hud-clock" aria-label="目前時間">
            <b>{now.toLocaleTimeString("zh-TW", { hour12: false })}</b>
            <span>{now.toLocaleDateString("zh-TW")} · 台北</span>
          </div>
          {siteIds.length > 1 && (
            <select value={siteId} onChange={(e) => { setSiteId(e.target.value); setSelected(null); }}>
              {siteIds.map((id) => <option key={id} value={id}>{id}</option>)}
            </select>
          )}
          <div className="cop-mode" role="group" aria-label="地圖模式">
            <button aria-current={mode === "2d" ? "page" : undefined} onClick={() => setMode("2d")}>2D</button>
            <button aria-current={mode === "3d" ? "page" : undefined} onClick={() => setMode("3d")}>3D 實景</button>
          </div>
        </div>
      </header>

      <div className="cop-body">
        <aside className="cop-side">
          <div className="cop-stat"><b>{counts.total}</b><span>追蹤中物件</span></div>
          <div className="cop-stat"><b>{counts.onMap}</b><span>地圖上可定位</span></div>
          <div className="cop-stat"><b>{counts.indoor}</b><span>室內定位</span></div>
          <div className="cop-stat"><b>{counts.stale}</b><span>位置過期</span></div>
          <div className="cop-stat"><b>{counts.unknown}</b><span>待補位置</span></div>
          <div className="cop-layer">
            <div className="cop-sim">
              <button disabled={!data || data.items.length === 0} onClick={exportPositions}>匯出目前定位 CSV</button>
              <button onClick={() => importInputRef.current?.click()}>匯入 CSV 預覽</button>
              <input ref={importInputRef} hidden type="file" accept=".csv,text/csv" onChange={(e) => { void previewImport(e.target.files?.[0]); e.currentTarget.value = ""; }} />
            </div>
            {importPreview && <p className="cop-note">已讀取 {importPreview.length} 筆 CSV，現在只做預覽，尚未寫入後端。</p>}
            {importClassification && <p className="cop-note">預覽分類：新增 {importClassification.createRows.length} 列、更新 {importClassification.updateRows.length} 列、錯誤 {importClassification.invalidRows.length} 列。</p>}
            {importInspection && (importInspection.missingRows.length > 0 || importInspection.duplicateValues.length > 0) && (
              <p className="cop-error" role="alert">
                CSV 預覽發現問題：
                {importInspection.missingRows.length > 0 && `第 ${importInspection.missingRows.join("、")} 列缺少資產編號。`}
                {importInspection.duplicateValues.length > 0 && `重複編號：${importInspection.duplicateValues.join("、")}。`}
              </p>
            )}
            {importError && <p className="cop-error" role="alert">CSV 匯入失敗：{importError}</p>}
          </div>
          {indoorFloors.length > 0 && (
            <div className="cop-layer">
              <label className="cop-district">室內樓層
                <select value={selectedFloorId} onChange={(e) => setSelectedFloorId(e.target.value)}>
                  {indoorFloors.map((floor) => <option key={floor} value={floor}>{floor}</option>)}
                </select>
              </label>
              <p className="cop-note">{selectedFloorId} 目前有 {selectedFloorPositions.length} 個室內定位點；2D 戶外地圖不會把它們畫成 GPS。</p>
              {floorGeometryError && <p className="cop-note">尚未載入樓層平面圖：{floorGeometryError}</p>}
              {selectedFloorPositions.length > 0 && (
                <ul className="cop-searchres" aria-label={`${selectedFloorId} 室內定位物件`}>
                  {selectedFloorPositions.slice(0, 20).map((p) => (
                    <li key={p.id}>
                      <button onClick={() => setSelected(p)}>
                        <b>{p.assetId || "未命名物件"}</b>
                        <small>{positionCoordinateLabel(p)}</small>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
          <div className="cop-layer">
            <label className="cop-check"><input type="checkbox" checked={showShelters} onChange={(e) => setShowShelters(e.target.checked)} /> 防護圖層（避難所）</label>
            <div className="cop-legend">
              <span><i style={{ background: SHELTER_COLORS.air_raid }} />{SHELTER_LABELS.air_raid}</span>
            </div>
            <p className="cop-note">真實資料：臺北市防空避難所（臺北市警察局，data.taipei 開放資料）。低倍率叢集、放大散點。</p>
            <label className="cop-district">行政區
              <select value={districtFilter} onChange={(e) => setDistrictFilter(e.target.value)}>
                <option value="">全部行政區</option>
                {districts.map((d) => <option key={d} value={d}>{d}</option>)}
              </select>
            </label>
            <div className="cop-shelterstat">
              顯示 <b>{shelterStats.count.toLocaleString()}</b> 處｜可容納 <b>{shelterStats.capacity.toLocaleString()}</b> 人
            </div>
            <div className="cop-viewtoggle" role="group" aria-label="避難所呈現方式">
              <button aria-current={shelterView === "cluster" ? "true" : undefined} onClick={() => setShelterView("cluster")}>叢集</button>
              <button aria-current={shelterView === "heat" ? "true" : undefined} onClick={() => setShelterView("heat")}>容量熱力圖</button>
            </div>
            {shelterView === "heat" && (
              <div className="cop-heatlegend"><span>收容量</span><i className="cop-heatbar" /><span>低→高</span></div>
            )}
            <input
              className="cop-search"
              type="search"
              placeholder="搜尋避難所名稱／地址"
              value={searchQuery}
              onChange={(e) => runSearch(e.target.value)}
            />
            {searchResults.length > 0 && (
              <ul className="cop-searchres">
                {searchResults.map((s, i) => (
                  <li key={i}><button onClick={() => focusShelter(s)}><b>{s.name}</b><small>{s.district}｜{s.address}</small></button></li>
                ))}
              </ul>
            )}
            {searchQuery.trim() && searchResults.length === 0 && <p className="cop-note">查無符合的避難所。</p>}
            <div className="cop-sim">
              <button onClick={() => setNearestMode((m) => !m)}>{nearestMode ? "✕ 結束找最近避難所" : "📍 找最近避難所"}</button>
            </div>
            {nearestMode && <p className="cop-note">點地圖任一處，標出最近 3 個避難所與直線距離。</p>}
            {nearestList.length > 0 && (
              <ol className="cop-nearest">
                {nearestList.map((n, i) => (
                  <li key={i}><b>{fmtDist(n.dist)}</b>｜{n.name}{n.capacity ? `｜${n.capacity} 人` : ""}</li>
                ))}
              </ol>
            )}
          </div>
          <div className="cop-layer">
            <label className="cop-check"><input type="checkbox" checked={showDeployment} onChange={(e) => setShowDeployment(e.target.checked)} /> 佈置層（自方資產）</label>
            <div className="cop-legend">
              {ASSET_KINDS.map((k) => (
                <label key={k} className="cop-filter"><input type="checkbox" checked={kindFilter.has(k)} onChange={() => toggleKind(k)} /><span>{ASSET_META[k].glyph} {ASSET_META[k].label}</span></label>
              ))}
            </div>
            <div className="cop-sim">
              <button onClick={() => setPlaying((p) => !p)}>{playing ? "⏸ 暫停模擬" : "▶ 移動模擬"}</button>
              {simStep > 0 && <button className="cop-sim-reset" onClick={() => { setPlaying(false); setSimStep(0); }}>⟲ 歸零</button>}
            </div>
            <label className="cop-check"><input type="checkbox" checked={showPlanned} onChange={(e) => setShowPlanned(e.target.checked)} /> 未來配置（規劃佈署）</label>
            <p className="cop-note">以人員調度安全為優先（非監控）；範例部署，之後接後端資產類型即換真資料（另卡）。</p>
          </div>
          <div className="cop-layer">
            <button className={`cop-alert-btn ${alertOn ? "on" : ""}`} onClick={() => { setAlertOn((a) => !a); if (!alertOn) setShowShelters(true); }}>
              {alertOn ? "解除演練警報" : "⚠ 發布演練警報"}
            </button>
            <p className="cop-note">演練用：模擬收到官方警報→提示居民前往避難所。正式接官方防空/災防告警。</p>
          </div>
          {data && <p className="cop-updated">最後更新：{new Date(data.serverTime).toLocaleTimeString()}</p>}
          {loading && !data && <p className="cop-skel">載入中…</p>}
          {error && <p className="cop-error" role="alert">{error}</p>}
          {data && counts.total === 0 && !error && (
            <p className="cop-empty">尚未收到任何位置。請確認裝置上報與站點選擇。</p>
          )}
          {data && counts.total > 0 && counts.onMap === 0 && counts.indoor > 0 && !error && (
            <p className="cop-empty">目前都是室內座標，請切換室內樓層視圖查看。</p>
          )}
        </aside>

        <div className="cop-map-wrap">
          {alertOn && (
            <div className="cop-alert-banner" role="alert">
              ⚠ 防空／災害警報（演練）——請民眾就近前往避難所；民防與應變單位已同步此態勢。
            </div>
          )}
          {mode === "2d" ? (
            <div ref={mapContainer} className="cop-map" />
          ) : (
            <div className="cop-3d-placeholder">
              <b>3D 實景（非即時）</b>
              <span>沉浸 3D 作戰圖排 Phase2/3（Cesium＋實景 3D 圖磚）。目前請用 2D 作為營運真相。</span>
            </div>
          )}

          {floorGeometry && selectedFloorId && floorGeometry.floorId === selectedFloorId && (
            <FloorPlan2D geometry={floorGeometry} positions={selectedFloorPositions} onSelect={setSelected} />
          )}

          {selected && (
            <div className="cop-card" role="dialog" aria-label="物件摘要">
              <button className="cop-card-x" onClick={() => setSelected(null)} aria-label="關閉">×</button>
              <h3>物件 {selected.assetId.slice(0, 8)}</h3>
              <dl>
                <dt>時間</dt><dd>{new Date(selected.estimatedAt).toLocaleString()}</dd>
                <dt>品質</dt><dd><span style={{ color: qualityColor(selected.qualityBand) }}>●</span> {qualityLabel(selected.qualityBand)}（{selected.qualityScore}）</dd>
                <dt>來源</dt><dd>{selected.sourceType}{selected.simulated ? "（模擬）" : ""}</dd>
                <dt>座標</dt><dd>{positionCoordinateLabel(selected)}</dd>
              </dl>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
