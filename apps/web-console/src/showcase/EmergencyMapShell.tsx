// 谷歌風緊急救援地圖殼：滿版地圖 + 浮動搜尋 pill + 右下工具列 + 左側側欄 + marker + 彈卡。
// H1-H5 交付：UI 骨架 + 三模式底圖 + 中英切換 + 醫療/避難 marker + 圖層 toggle + PoiCard。
// 下個 slice (H6-H7)：掛到 App.tsx、真實 data.gov.tw CSV loader。
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import maplibregl, { type Map as MapLibreMap, type Marker } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { Protocol } from "pmtiles";
import { getBasemapStyle, BASEMAP_MODES, BASEMAP_CAMERA, type BasemapMode, type MapTheme } from "./mapStyles";
import { tShowcase, type ShowcaseLocale } from "./i18nShowcase";
import { ALL_POIS, POI_COLORS, POI_GLYPHS, type Poi } from "./poiData";
import { PoiCard } from "./PoiCard";
import { loadOpenData, type ShelterRecord, type MedicalRecord } from "./openDataLoader";
import { downloadFhirBundle } from "./fhirLocationExport";
import { fetchRoute, formatDistance, formatDuration, haversine, distanceToLineString, maneuverArrow, type RouteResult, type RouteProfile } from "./routing";
import { fetchFlightsNear, flightsToGeoJSON, type Flight } from "./adsb";
// 2026-12-17 Wilson 回饋：重疊 model 不妥、暫不用 landmarkModels；保留檔供未來參考

// 註冊 pmtiles 協定（city3d 底圖需要）；MapLibre 的 addProtocol 允許重複呼叫但會覆蓋、
// 用 flag 保護避免與 CopConsole/CivilDefDemo/GovernmentMapPreview 重複註冊時的多餘建構。
declare global { interface Window { __pmtilesRegistered?: boolean } }
if (typeof window !== "undefined" && !window.__pmtilesRegistered) {
  maplibregl.addProtocol("pmtiles", new Protocol().tile);
  window.__pmtilesRegistered = true;
}

interface Props {
  onClose?: () => void;
  defaultLocale?: ShowcaseLocale;
}

type Category = "medical" | "shelter";
const TAIPEI: [number, number] = [121.5654, 25.0330];
const DEFAULT_ZOOM = 11;

export function EmergencyMapShell({ onClose, defaultLocale = "zh-TW" }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [basemap, setBasemap] = useState<BasemapMode>("city3d");
  const [theme, setTheme] = useState<MapTheme>(() => {
    if (typeof window === "undefined") return "light";
    const saved = window.localStorage.getItem("lc1.mapTheme");
    if (saved === "dark" || saved === "light") return saved;
    return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  const [locale, setLocale] = useState<ShowcaseLocale>(defaultLocale);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [layerMenuOpen, setLayerMenuOpen] = useState(false);
  const [visible, setVisible] = useState<Set<Category>>(new Set(["medical", "shelter"]));
  const [selectedPoi, setSelectedPoi] = useState<Poi | null>(null);
  const [search, setSearch] = useState("");
  const [pois, setPois] = useState<readonly Poi[]>(ALL_POIS);
  // F1 大資料集：醫院 + 避難所分流。pois 走 React Marker（少量、有彈卡）、allShelters 走 maplibre native circle layer（6052 筆）+ 清單 drawer。
  const [allShelters, setAllShelters] = useState<readonly ShelterRecord[]>([]);
  const [allMedical, setAllMedical] = useState<readonly MedicalRecord[]>([]);
  const [resourceListOpen, setResourceListOpen] = useState(false);
  const [resourceListTab, setResourceListTab] = useState<"shelter" | "medical">("shelter");
  const [resourceDistrictFilter, setResourceDistrictFilter] = useState<string>("");
  const [resourceSearch, setResourceSearch] = useState("");
  const [dataSource, setDataSource] = useState<{ medical: "taipei-opendata" | "wikidata" | "csv" | "demo"; shelter: "taipei-opendata" | "wikidata" | "csv" | "demo"; loading: boolean }>({ medical: "demo", shelter: "demo", loading: true });

  // S6 導航模式 state
  const [navMode, setNavMode] = useState<boolean>(false);
  const [navStart, setNavStart] = useState<[number, number] | null>(null);
  const [navEnd, setNavEnd] = useState<[number, number] | null>(null);
  const [navRoute, setNavRoute] = useState<RouteResult | null>(null);
  const [navLoading, setNavLoading] = useState(false);
  const [navError, setNavError] = useState<string | null>(null);
  const [navProfile, setNavProfile] = useState<RouteProfile>("driving");
  const [navPanelOpen, setNavPanelOpen] = useState(false);
  const navMarkersRef = useRef<Marker[]>([]);

  // S6-C 跟隨導航 state
  const [followActive, setFollowActive] = useState(false);
  const [followMode, setFollowMode] = useState<"gps" | "demo">("gps");
  const [followPos, setFollowPos] = useState<[number, number] | null>(null);
  const [followStepIdx, setFollowStepIdx] = useState(0);
  const [followError, setFollowError] = useState<string | null>(null);
  const [followArrived, setFollowArrived] = useState(false);
  const [voiceOn, setVoiceOn] = useState(true);
  const followMarkerRef = useRef<Marker | null>(null);
  const followWatchIdRef = useRef<number | null>(null);
  const followDemoRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const spokenStepRef = useRef<number>(-1);
  const offRouteCountRef = useRef<number>(0);
  const [rerouting, setRerouting] = useState(false);

  // S5 民航機 adsb.lol state
  const [showFlights, setShowFlights] = useState(false);
  const [flights, setFlights] = useState<Flight[]>([]);
  const [selectedFlight, setSelectedFlight] = useState<Flight | null>(null);
  const [flightsError, setFlightsError] = useState<string | null>(null);
  const flightsPollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const t = useMemo(() => (key: string) => tShowcase(locale, key), [locale]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const m = new maplibregl.Map({
      container: containerRef.current,
      style: getBasemapStyle("city3d", theme),
      center: TAIPEI,
      zoom: 15.5,
      pitch: 60,
      bearing: -17,
      attributionControl: false,
      // 2026-12-17 Wilson: 桌機 3D 延遲動態優化
      fadeDuration: 0,              // 取消預設 300ms 淡入淡出動畫
      maxTileCacheSize: 500,        // 預設 50 → 500，pan 回頭不重抓
      renderWorldCopies: false,     // 台灣地圖不需世界環繞、省 GPU
      // 2026-12-17 Wilson: 仰角可壓更低（更水平）、預設最大 60°→85°（接近水平視角）
      maxPitch: 85,
    });
    m.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    m.addControl(new maplibregl.ScaleControl({ maxWidth: 120, unit: "metric" }), "bottom-left");
    mapRef.current = m;
    (window as unknown as { __lc1Map?: maplibregl.Map }).__lc1Map = m;  // debug only
    return () => {
      m.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const m = mapRef.current;
    if (!m) return;
    m.setStyle(getBasemapStyle(basemap, theme));
    const cam = BASEMAP_CAMERA[basemap];
    // city3d 需要 zoom≥14 才會看到建築；自動 zoom in、並在 styledata 載入後再套相機、避免被 setStyle 吃掉。
    const applyCam = () => {
      m.easeTo({
        pitch: cam.pitch,
        bearing: cam.bearing,
        zoom: basemap === "city3d" ? Math.max(m.getZoom(), 15.5) : m.getZoom(),
        duration: 700,
      });
    };
    m.once("styledata", applyCam);
  }, [basemap, theme]);

  useEffect(() => {
    if (typeof window !== "undefined") window.localStorage.setItem("lc1.mapTheme", theme);
  }, [theme]);

  // S6 nav: 當 navMode 開啟時、地圖 click 設起點/終點
  useEffect(() => {
    const m = mapRef.current;
    if (!m) return;
    if (!navMode) return;
    const onClick = (e: maplibregl.MapMouseEvent) => {
      const coord: [number, number] = [e.lngLat.lng, e.lngLat.lat];
      if (!navStart) {
        setNavStart(coord);
        setNavRoute(null);
        setNavError(null);
      } else if (!navEnd) {
        setNavEnd(coord);
      } else {
        // 已有兩點：第三次點 = 重設起點
        setNavStart(coord);
        setNavEnd(null);
        setNavRoute(null);
        setNavError(null);
      }
    };
    m.on("click", onClick);
    m.getCanvas().style.cursor = "crosshair";
    return () => {
      m.off("click", onClick);
      m.getCanvas().style.cursor = "";
    };
  }, [navMode, navStart, navEnd]);

  // S6 nav: 起終點都有 → 自動 call OSRM
  useEffect(() => {
    if (!navStart || !navEnd) return;
    let cancelled = false;
    setNavLoading(true);
    setNavError(null);
    fetchRoute(navStart, navEnd, navProfile)
      .then((r) => { if (!cancelled) { setNavRoute(r); setNavPanelOpen(true); } })
      .catch((err) => { if (!cancelled) setNavError(err.message ?? String(err)); })
      .finally(() => { if (!cancelled) setNavLoading(false); });
    return () => { cancelled = true; };
  }, [navStart, navEnd, navProfile]);

  // S6 nav: 繪製 start/end marker + route LineString
  useEffect(() => {
    const m = mapRef.current;
    if (!m) return;
    // 清舊 markers
    navMarkersRef.current.forEach((mk) => mk.remove());
    navMarkersRef.current = [];
    if (navStart) {
      const el = document.createElement("div");
      el.style.cssText = "width:28px;height:28px;border-radius:14px;background:#1a73e8;border:3px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.4);display:flex;align-items:center;justify-content:center;color:#fff;font-size:14px;font-weight:700;";
      el.textContent = "A";
      navMarkersRef.current.push(new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat(navStart).addTo(m));
    }
    if (navEnd) {
      const el = document.createElement("div");
      el.style.cssText = "width:28px;height:28px;border-radius:14px;background:#d93025;border:3px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.4);display:flex;align-items:center;justify-content:center;color:#fff;font-size:14px;font-weight:700;";
      el.textContent = "B";
      navMarkersRef.current.push(new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat(navEnd).addTo(m));
    }
    // 繪製路線
    const ensureRouteLayer = () => {
      if (!m.isStyleLoaded()) { m.once("styledata", ensureRouteLayer); return; }
      const src = m.getSource("nav-route") as maplibregl.GeoJSONSource | undefined;
      const emptyFC: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };
      const data: GeoJSON.FeatureCollection = navRoute
        ? { type: "FeatureCollection", features: [{ type: "Feature", properties: {}, geometry: navRoute.geometry }] }
        : emptyFC;
      if (src) {
        src.setData(data);
      } else {
        m.addSource("nav-route", { type: "geojson", data });
        m.addLayer({
          id: "nav-route-casing",
          type: "line",
          source: "nav-route",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: { "line-color": "#0b57d0", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 6, 16, 12] },
        });
        m.addLayer({
          id: "nav-route-line",
          type: "line",
          source: "nav-route",
          layout: { "line-cap": "round", "line-join": "round" },
          paint: { "line-color": "#4285f4", "line-width": ["interpolate", ["linear"], ["zoom"], 10, 4, 16, 8] },
        });
      }
    };
    ensureRouteLayer();
  }, [navStart, navEnd, navRoute, basemap, theme]);

  // S6-C 跟隨導航：Geolocation watch / Demo 模擬 / 自動翻 step / 語音
  const stopFollow = () => {
    if (followWatchIdRef.current != null && navigator.geolocation) {
      navigator.geolocation.clearWatch(followWatchIdRef.current);
      followWatchIdRef.current = null;
    }
    if (followDemoRef.current) {
      clearInterval(followDemoRef.current);
      followDemoRef.current = null;
    }
    if (followMarkerRef.current) {
      followMarkerRef.current.remove();
      followMarkerRef.current = null;
    }
    spokenStepRef.current = -1;
  };

  const speak = (text: string) => {
    if (!voiceOn || typeof window === "undefined" || !window.speechSynthesis) return;
    try {
      window.speechSynthesis.cancel();
      const u = new SpeechSynthesisUtterance(text);
      u.lang = locale === "en" ? "en-US" : "zh-TW";
      u.rate = 1.05;
      u.pitch = 1.0;
      window.speechSynthesis.speak(u);
    } catch { /* ignore */ }
  };

  // 收到新位置：更新 marker、算最近 step、到達判斷、語音
  const handleFollowPos = (pos: [number, number]) => {
    const r = navRoute;
    if (!r) return;
    setFollowPos(pos);
    const m = mapRef.current;
    if (m) {
      if (!followMarkerRef.current) {
        const el = document.createElement("div");
        el.style.cssText = "width:22px;height:22px;border-radius:11px;background:#1a73e8;border:3px solid #fff;box-shadow:0 0 0 2px rgba(26,115,232,.3),0 2px 6px rgba(0,0,0,.4);";
        followMarkerRef.current = new maplibregl.Marker({ element: el, anchor: "center" }).setLngLat(pos).addTo(m);
      } else {
        followMarkerRef.current.setLngLat(pos);
      }
      // 相機跟隨
      m.easeTo({ center: pos, duration: 800 });
    }
    // 算當前 step index：找距離 pos 最近的「尚未經過」step
    let bestIdx = followStepIdx;
    let bestDist = Infinity;
    for (let i = followStepIdx; i < r.steps.length; i++) {
      const d = haversine(pos, r.steps[i].location);
      if (d < bestDist) { bestDist = d; bestIdx = i; }
    }
    // 若距離下個 step 起點 <30m、前進一步
    const nextIdx = Math.min(bestIdx + 1, r.steps.length - 1);
    const distToNext = haversine(pos, r.steps[nextIdx].location);
    const useIdx = distToNext < 30 ? nextIdx : bestIdx;
    if (useIdx !== followStepIdx) {
      setFollowStepIdx(useIdx);
      if (useIdx !== spokenStepRef.current) {
        spokenStepRef.current = useIdx;
        speak(r.steps[useIdx].instruction[locale] ?? r.steps[useIdx].instruction["zh-TW"]);
      }
    }
    // 終點判斷：距離終點 <30m
    if (navEnd && haversine(pos, navEnd) < 30) {
      setFollowArrived(true);
      stopFollow();
      speak(locale === "en" ? "You have arrived." : "您已抵達目的地");
      return;
    }
    // 偏離重算：距離 route LineString 最近點 > 50m 連續 3 次 → refetch
    const offDist = distanceToLineString(pos, r.geometry);
    if (offDist > 50) {
      offRouteCountRef.current += 1;
      if (offRouteCountRef.current >= 3 && !rerouting && navEnd) {
        setRerouting(true);
        speak(locale === "en" ? "Rerouting." : "重新規劃路線");
        fetchRoute(pos, navEnd, navProfile)
          .then((newRoute) => {
            setNavRoute(newRoute);
            setNavStart(pos);
            setFollowStepIdx(0);
            spokenStepRef.current = 0;
            offRouteCountRef.current = 0;
            if (newRoute.steps[0]) {
              speak(newRoute.steps[0].instruction[locale] ?? newRoute.steps[0].instruction["zh-TW"]);
            }
          })
          .catch((err) => { setNavError(err.message ?? String(err)); })
          .finally(() => setRerouting(false));
      }
    } else {
      offRouteCountRef.current = 0;
    }
  };

  // 啟動 Follow：先試 GPS、失敗/拒絕 → demo 模擬
  const startFollow = () => {
    if (!navRoute) return;
    setFollowArrived(false);
    setFollowError(null);
    setFollowStepIdx(0);
    spokenStepRef.current = 0;
    speak(navRoute.steps[0].instruction[locale] ?? navRoute.steps[0].instruction["zh-TW"]);
    setFollowActive(true);
  };

  useEffect(() => {
    if (!followActive || !navRoute) { stopFollow(); return; }
    if (followMode === "gps" && typeof navigator !== "undefined" && navigator.geolocation) {
      const id = navigator.geolocation.watchPosition(
        (p) => handleFollowPos([p.coords.longitude, p.coords.latitude]),
        (err) => {
          // GPS 拒絕/失敗 → 自動切 demo
          setFollowError(err.message);
          setFollowMode("demo");
        },
        { enableHighAccuracy: true, maximumAge: 2000, timeout: 10000 },
      );
      followWatchIdRef.current = id;
      return () => { if (followWatchIdRef.current != null) navigator.geolocation.clearWatch(followWatchIdRef.current); followWatchIdRef.current = null; };
    }
    if (followMode === "demo") {
      // 沿 route geometry 每 1.2s 推進一個頂點
      const coords = navRoute.geometry.coordinates;
      let i = 0;
      handleFollowPos(coords[0] as [number, number]);
      followDemoRef.current = setInterval(() => {
        i = Math.min(i + 1, coords.length - 1);
        handleFollowPos(coords[i] as [number, number]);
        if (i >= coords.length - 1 && followDemoRef.current) {
          clearInterval(followDemoRef.current);
          followDemoRef.current = null;
        }
      }, 1200);
      return () => { if (followDemoRef.current) clearInterval(followDemoRef.current); followDemoRef.current = null; };
    }
  }, [followActive, followMode, navRoute]);

  // S5 民航機：showFlights → 每 15s poll adsb.lol
  useEffect(() => {
    if (!showFlights) {
      if (flightsPollRef.current) { clearInterval(flightsPollRef.current); flightsPollRef.current = null; }
      return;
    }
    const poll = () => {
      // 以台灣中心（台中附近）為中心、半徑 150nm（涵蓋全台 + 周邊空域）
      fetchFlightsNear(24.0, 121.0, 150)
        .then((fs) => { setFlights(fs); setFlightsError(null); })
        .catch((err) => setFlightsError(err.message ?? String(err)));
    };
    poll();
    flightsPollRef.current = setInterval(poll, 15000);
    return () => { if (flightsPollRef.current) clearInterval(flightsPollRef.current); flightsPollRef.current = null; };
  }, [showFlights]);

  // S5 民航機：flights 更新 → 刷新 GeoJSON source
  useEffect(() => {
    const m = mapRef.current;
    if (!m) return;
    const ensureFlightLayer = () => {
      if (!m.isStyleLoaded()) { m.once("styledata", ensureFlightLayer); return; }
      const data = flightsToGeoJSON(showFlights ? flights : []);
      const src = m.getSource("flights") as maplibregl.GeoJSONSource | undefined;
      if (src) { src.setData(data); }
      else {
        m.addSource("flights", { type: "geojson", data });
        m.addLayer({
          id: "flights-icon",
          type: "symbol",
          source: "flights",
          layout: {
            "text-field": "✈",
            "text-size": ["interpolate", ["linear"], ["get", "altFt"], 0, 16, 10000, 20, 35000, 24],
            "text-rotate": ["get", "trackDeg"],
            "text-rotation-alignment": "map",
            "text-allow-overlap": true,
            "text-ignore-placement": true,
          },
          paint: {
            "text-color": "#1a73e8",
            "text-halo-color": "#ffffff",
            "text-halo-width": 2,
          },
        });
        m.addLayer({
          id: "flights-label",
          type: "symbol",
          source: "flights",
          minzoom: 9,
          layout: {
            "text-field": ["coalesce", ["get", "flight"], ["get", "reg"], ["get", "hex"]] as maplibregl.ExpressionSpecification,
            "text-font": ["NotoSans-Regular"],
            "text-size": 10,
            "text-offset": [0, 1.2],
            "text-anchor": "top",
            "text-allow-overlap": false,
          },
          paint: { "text-color": "#0b3b7a", "text-halo-color": "#ffffff", "text-halo-width": 1.5 },
        });
        // 點飛機 icon 彈卡
        m.on("click", "flights-icon", (e) => {
          const f = e.features?.[0];
          if (!f) return;
          const p = f.properties as Record<string, string | number>;
          setSelectedFlight({
            hex: String(p.hex),
            flight: p.flight ? String(p.flight) : undefined,
            type: p.type ? String(p.type) : undefined,
            reg: p.reg ? String(p.reg) : undefined,
            lat: (f.geometry as GeoJSON.Point).coordinates[1],
            lon: (f.geometry as GeoJSON.Point).coordinates[0],
            altFt: Number(p.altFt),
            speedKnots: Number(p.speedKnots),
            trackDeg: Number(p.trackDeg),
          });
        });
        m.on("mouseenter", "flights-icon", () => { m.getCanvas().style.cursor = "pointer"; });
        m.on("mouseleave", "flights-icon", () => { m.getCanvas().style.cursor = ""; });
      }
    };
    ensureFlightLayer();
  }, [flights, showFlights, basemap, theme]);

  // F1 全量避難所（6052 筆）走 maplibre native circle layer、避免 React Marker 卡死
  const [selectedShelter, setSelectedShelter] = useState<ShelterRecord | null>(null);
  useEffect(() => {
    const m = mapRef.current;
    if (!m) return;
    let retries = 0;
    const ensureShelterLayer = () => {
      if (!m.isStyleLoaded()) {
        // isStyleLoaded 可能回 false、在 styledata 後重試；最多 10 次
        if (retries++ < 10) { setTimeout(ensureShelterLayer, 300); }
        return;
      }
      retries = 0;
      const showShelters = visible.has("shelter") && allShelters.length > 0;
      const features = showShelters ? allShelters.map((s) => ({
        type: "Feature" as const,
        geometry: { type: "Point" as const, coordinates: [s.lng, s.lat] },
        properties: {
          id: s.id,
          name: s.name["zh-TW"],
          district: s.district ?? "",
          capacity: s.capacity ?? 0,
          buildingType: s.shelterBuildingType ?? "",
          kind: s.kind,
          address: s.address?.["zh-TW"] ?? "",
        },
      })) : [];
      const data: GeoJSON.FeatureCollection = { type: "FeatureCollection", features };
      const src = m.getSource("shelters-bulk") as maplibregl.GeoJSONSource | undefined;
      if (src) { src.setData(data); }
      else {
        m.addSource("shelters-bulk", { type: "geojson", data });
        m.addLayer({
          id: "shelters-bulk-circle",
          type: "circle",
          source: "shelters-bulk",
          minzoom: 11,
          paint: {
            "circle-radius": ["interpolate", ["linear"], ["zoom"], 11, 2, 14, 4, 17, 7],
            "circle-color": "#ea580c",
            "circle-opacity": 0.75,
            "circle-stroke-width": 1,
            "circle-stroke-color": "#ffffff",
          },
        });
        m.on("click", "shelters-bulk-circle", (e) => {
          const f = e.features?.[0];
          if (!f) return;
          const p = f.properties as Record<string, string | number>;
          const shelter = allShelters.find((s) => s.id === String(p.id));
          if (shelter) setSelectedShelter(shelter);
        });
        m.on("mouseenter", "shelters-bulk-circle", () => { m.getCanvas().style.cursor = "pointer"; });
        m.on("mouseleave", "shelters-bulk-circle", () => { m.getCanvas().style.cursor = ""; });
      }
      // 確保 shelter circle 層在最上方（city3d 的 building-3d fill-extrusion 會把 circle 蓋掉）
      try { m.moveLayer("shelters-bulk-circle"); } catch { /* ignore */ }
    };
    ensureShelterLayer();
  }, [allShelters, visible, basemap, theme]);

  // 2026-12-17 Wilson 回饋：竹節重疊 model 不妥、移除；101 回到 OSM 原方柱（金色高樓層表現）

  const resetNav = () => {
    stopFollow();
    setFollowActive(false);
    setFollowArrived(false);
    setFollowPos(null);
    setFollowStepIdx(0);
    setFollowError(null);
    setNavStart(null);
    setNavEnd(null);
    setNavRoute(null);
    setNavError(null);
    setNavPanelOpen(false);
  };

  // 嘗試載入真實開放資料、失敗則保留 demo。
  useEffect(() => {
    let cancelled = false;
    loadOpenData().then((r) => {
      if (cancelled) return;
      // medical 全部走 React Marker（183 筆、有彈卡 OK）；shelter 6052 筆太多、
      // Marker 只顯「公有/首都/主要」前 50 筆代表性當彈卡入口、全量走 maplibre circle layer + 清單 drawer。
      const shelterMarkerSample = r.shelterFull.filter((s) => s.shelterBuildingType === "公有建築物").slice(0, 50) as readonly Poi[];
      setPois([...r.medical, ...shelterMarkerSample]);
      setAllShelters(r.shelterFull);
      setAllMedical(r.medicalFull);
      setDataSource({ medical: r.medicalSource, shelter: r.shelterSource, loading: false });
    }).catch(() => { if (!cancelled) setDataSource((s) => ({ ...s, loading: false })); });
    return () => { cancelled = true; };
  }, []);

  // 載入 markers、依照 visibleCategories 與搜尋過濾
  useEffect(() => {
    if (!mapRef.current) return;
    const markers: Marker[] = [];
    const searchLower = search.trim().toLowerCase();
    const filtered = pois.filter((p) => {
      if (!visible.has(p.category)) return false;
      if (!searchLower) return true;
      return (
        p.name["zh-TW"].toLowerCase().includes(searchLower) ||
        p.name.en.toLowerCase().includes(searchLower) ||
        (p.address?.["zh-TW"].toLowerCase().includes(searchLower) ?? false) ||
        (p.address?.en.toLowerCase().includes(searchLower) ?? false)
      );
    });
    for (const poi of filtered) {
      const el = document.createElement("button");
      el.type = "button";
      el.setAttribute("aria-label", poi.name[locale]);
      el.style.cssText = [
        "width:30px",
        "height:30px",
        "border-radius:15px",
        `background:${POI_COLORS[poi.kind]}`,
        "color:#fff",
        "display:flex",
        "align-items:center",
        "justify-content:center",
        "font-size:15px",
        "line-height:1",
        "cursor:pointer",
        "box-shadow:0 1px 3px rgba(0,0,0,0.35)",
        "border:2px solid #fff",
        "padding:0",
      ].join(";");
      el.textContent = POI_GLYPHS[poi.kind];
      el.addEventListener("click", (ev) => {
        ev.stopPropagation();
        setSelectedPoi(poi);
      });
      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([poi.lng, poi.lat])
        .addTo(mapRef.current!);
      markers.push(marker);
    }
    return () => markers.forEach((mk) => mk.remove());
  }, [visible, search, locale, pois]);

  const handleLocate = () => {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => mapRef.current?.flyTo({ center: [pos.coords.longitude, pos.coords.latitude], zoom: 15 }),
      () => void 0,
      { timeout: 5000 },
    );
  };
  const handleZoomIn = () => mapRef.current?.zoomIn();
  const handleZoomOut = () => mapRef.current?.zoomOut();
  const toggleCategory = (cat: Category) => {
    setVisible((prev) => {
      const next = new Set(prev);
      if (next.has(cat)) next.delete(cat);
      else next.add(cat);
      return next;
    });
  };

  return (
    <div style={styles.root} data-testid="emergency-map-shell">
      <div ref={containerRef} style={styles.mapContainer} />

      <div style={styles.searchPill} role="search">
        <button style={styles.iconBtn} onClick={() => setDrawerOpen(true)} aria-label={t("showcase.action.menu")}>☰</button>
        <input
          style={styles.searchInput}
          placeholder={t("showcase.search.placeholder")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label={t("showcase.search.placeholder")}
        />
        <select
          style={styles.localeSelect}
          value={locale}
          onChange={(e) => setLocale(e.target.value as ShowcaseLocale)}
          aria-label="Language"
        >
          <option value="zh-TW">繁中</option>
          <option value="en">EN</option>
        </select>
        {onClose && (
          <button style={styles.iconBtn} onClick={onClose} aria-label={t("showcase.action.close")}>✕</button>
        )}
      </div>

      <div style={{ ...styles.demoBadge, background: dataSource.loading ? "rgba(26,115,232,0.95)" : (dataSource.medical !== "demo" && dataSource.shelter !== "demo") ? "rgba(52,168,83,0.95)" : "rgba(251,188,4,0.95)", color: dataSource.loading || (dataSource.medical !== "demo" && dataSource.shelter !== "demo") ? "#fff" : "#202124" }}>
        {dataSource.loading ? t("showcase.hint.loading")
          : (dataSource.medical !== "demo" && dataSource.shelter !== "demo") ? `Open Data · ${dataSourceLabel(dataSource)}`
          : t("showcase.badge.demo")}
      </div>

      {/* S2-I 快捷 category chip（主畫面可見、不必開側欄）*/}
      {!followActive && !navMode && (() => {
        const showAll = visible.has("medical") && visible.has("shelter");
        const medOnly = visible.has("medical") && !visible.has("shelter");
        const shelterOnly = visible.has("shelter") && !visible.has("medical");
        const chipBase: CSSProperties = {
          padding: "6px 14px", borderRadius: 18, border: "1px solid #dadce0",
          background: "#fff", color: "#202124", fontSize: 13, fontWeight: 500,
          cursor: "pointer", boxShadow: "0 1px 3px rgba(0,0,0,0.12)",
          display: "inline-flex", alignItems: "center", gap: 4, whiteSpace: "nowrap",
        };
        const chipActive: CSSProperties = { background: "#1a73e8", color: "#fff", border: "1px solid #1a73e8" };
        return (
          <div style={styles.filterChips} role="group" aria-label={t("showcase.filter.label")}>
            <button style={{ ...chipBase, ...(showAll ? chipActive : {}) }} onClick={() => setVisible(new Set(["medical", "shelter"]))}>📋 {t("showcase.filter.all")}</button>
            <button style={{ ...chipBase, ...(medOnly ? chipActive : {}) }} onClick={() => setVisible(new Set(["medical"]))}>🏥 {t("showcase.layer.medical")}</button>
            <button style={{ ...chipBase, ...(shelterOnly ? chipActive : {}) }} onClick={() => setVisible(new Set(["shelter"]))}>🏠 {t("showcase.layer.shelter")}</button>
          </div>
        );
      })()}

      <div style={styles.toolbar} role="toolbar" aria-label="Map controls">
        <button style={styles.toolBtn} onClick={handleLocate} title={t("showcase.action.locate")} aria-label={t("showcase.action.locate")}>📍</button>
        <button style={styles.toolBtn} onClick={handleZoomIn} title={t("showcase.action.zoomIn")} aria-label={t("showcase.action.zoomIn")}>＋</button>
        <button style={styles.toolBtn} onClick={handleZoomOut} title={t("showcase.action.zoomOut")} aria-label={t("showcase.action.zoomOut")}>－</button>
        <button style={styles.toolBtn} onClick={() => setLayerMenuOpen((v) => !v)} title={t("showcase.action.layers")} aria-label={t("showcase.action.layers")}>🗺️</button>
        <button
          style={styles.toolBtn}
          onClick={() => setTheme((t) => t === "dark" ? "light" : "dark")}
          title={theme === "dark" ? t("showcase.action.lightMode") : t("showcase.action.darkMode")}
          aria-label={theme === "dark" ? t("showcase.action.lightMode") : t("showcase.action.darkMode")}
        >
          {theme === "dark" ? "☀️" : "🌙"}
        </button>
        <button
          style={{ ...styles.toolBtn, ...(navMode ? { background: "#1a73e8", color: "#fff" } : {}) }}
          onClick={() => { setNavMode((v) => !v); if (navMode) resetNav(); }}
          title={navMode ? t("showcase.nav.exit") : t("showcase.nav.enter")}
          aria-label={navMode ? t("showcase.nav.exit") : t("showcase.nav.enter")}
        >
          🧭
        </button>
        <button
          style={{ ...styles.toolBtn, ...(showFlights ? { background: "#1a73e8", color: "#fff" } : {}) }}
          onClick={() => setShowFlights((v) => !v)}
          title={showFlights ? t("showcase.flights.hide") : t("showcase.flights.show")}
          aria-label={showFlights ? t("showcase.flights.hide") : t("showcase.flights.show")}
        >
          ✈
        </button>
        <button
          style={{ ...styles.toolBtn, ...(resourceListOpen ? { background: "#1a73e8", color: "#fff" } : {}) }}
          onClick={() => setResourceListOpen((v) => !v)}
          title={t("showcase.resources.toggle")}
          aria-label={t("showcase.resources.toggle")}
        >
          📋
        </button>
      </div>

      {layerMenuOpen && (
        <div style={styles.layerMenu} role="menu">
          <div style={styles.layerMenuTitle}>{t("showcase.panel.layers")}</div>
          {BASEMAP_MODES.map((m) => (
            <button
              key={m}
              style={{ ...styles.layerBtn, ...(basemap === m ? styles.layerBtnActive : {}) }}
              onClick={() => { setBasemap(m); setLayerMenuOpen(false); }}
              role="menuitemradio"
              aria-checked={basemap === m}
            >
              {t(`showcase.basemap.${m}`)}
            </button>
          ))}
        </div>
      )}

      {drawerOpen && (
        <aside style={styles.drawer} aria-label={t("showcase.action.menu")}>
          <div style={styles.drawerHeader}>
            <div>
              <strong style={{ fontSize: 16, color: "#202124" }}>{t("showcase.title")}</strong>
              <div style={{ fontSize: 12, color: "#5f6368", marginTop: 2 }}>{t("showcase.subtitle")}</div>
            </div>
            <button style={styles.iconBtn} onClick={() => setDrawerOpen(false)} aria-label={t("showcase.action.close")}>✕</button>
          </div>
          <div style={styles.drawerBody}>
            <div style={styles.drawerSectionTitle}>{t("showcase.panel.layers")}</div>
            <label style={styles.toggleRow}>
              <input type="checkbox" checked={visible.has("medical")} onChange={() => toggleCategory("medical")} />
              <span style={{ ...styles.dot, background: POI_COLORS.hospital }} />
              {t("showcase.layer.medical")}
            </label>
            <label style={styles.toggleRow}>
              <input type="checkbox" checked={visible.has("shelter")} onChange={() => toggleCategory("shelter")} />
              <span style={{ ...styles.dot, background: POI_COLORS.evacuation }} />
              {t("showcase.layer.shelter")}
            </label>
            <hr style={styles.hr} />
            <div style={styles.drawerSectionTitle}>{t("showcase.panel.legend")}</div>
            <LegendRow glyph={POI_GLYPHS.hospital} color={POI_COLORS.hospital} label={t("showcase.card.category.hospital")} />
            <LegendRow glyph={POI_GLYPHS.clinic} color={POI_COLORS.clinic} label={t("showcase.card.category.clinic")} />
            <LegendRow glyph={POI_GLYPHS.pharmacy} color={POI_COLORS.pharmacy} label={t("showcase.card.category.pharmacy")} />
            <LegendRow glyph={POI_GLYPHS.air_raid} color={POI_COLORS.air_raid} label={t("showcase.card.category.air_raid")} />
            <LegendRow glyph={POI_GLYPHS.evacuation} color={POI_COLORS.evacuation} label={t("showcase.card.category.evacuation")} />
            <hr style={styles.hr} />
            <div style={styles.drawerSectionTitle}>{t("showcase.panel.layers")} · {t("showcase.basemap.street")}</div>
            {BASEMAP_MODES.map((m) => (
              <label key={m} style={styles.toggleRow}>
                <input type="radio" name="basemap-drawer" checked={basemap === m} onChange={() => setBasemap(m)} />
                {t(`showcase.basemap.${m}`)}
              </label>
            ))}
          </div>
        </aside>
      )}

      {selectedPoi && (
        <PoiCard poi={selectedPoi} locale={locale} onClose={() => setSelectedPoi(null)} />
      )}

      {navMode && !navRoute && !navLoading && (
        <div style={styles.navHint} role="status">
          {!navStart
            ? t("showcase.nav.hintSetStart")
            : !navEnd
              ? t("showcase.nav.hintSetEnd")
              : t("showcase.nav.hintRouting")}
        </div>
      )}

      {navMode && navLoading && (
        <div style={styles.navHint} role="status">{t("showcase.nav.loading")}</div>
      )}

      {navMode && navError && (
        <div style={{ ...styles.navHint, background: "#d93025", color: "#fff" }} role="alert">
          {t("showcase.nav.error")}: {navError}
        </div>
      )}

      {navMode && navRoute && navPanelOpen && (
        <aside style={styles.navPanel} aria-label={t("showcase.nav.panel")}>
          <div style={styles.navHeader}>
            <div>
              <strong style={{ fontSize: 18, color: "#202124" }}>
                {formatDuration(navRoute.duration, locale)} · {formatDistance(navRoute.distance, locale)}
              </strong>
              <div style={{ fontSize: 12, color: "#5f6368", marginTop: 2 }}>
                {t(`showcase.nav.profile.${navProfile}`)} · {navRoute.steps.length} {t("showcase.nav.stepsCount")}
              </div>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              <select
                value={navProfile}
                onChange={(e) => setNavProfile(e.target.value as RouteProfile)}
                style={styles.navProfileSelect}
                aria-label={t("showcase.nav.profileLabel")}
              >
                <option value="driving">{t("showcase.nav.profile.driving")}</option>
                <option value="walking">{t("showcase.nav.profile.walking")}</option>
                <option value="cycling">{t("showcase.nav.profile.cycling")}</option>
              </select>
              <button style={styles.iconBtn} onClick={resetNav} aria-label={t("showcase.nav.reset")} title={t("showcase.nav.reset")}>↺</button>
              <button style={styles.iconBtn} onClick={() => setNavPanelOpen(false)} aria-label={t("showcase.action.close")} title={t("showcase.action.close")}>✕</button>
            </div>
          </div>
          {!followActive && (
            <div style={{ padding: "8px 14px", borderBottom: "1px solid #e8eaed", background: "#fff", display: "flex", gap: 8 }}>
              <button
                style={{ flex: 1, padding: "10px 12px", background: "#1a73e8", color: "#fff", border: "none", borderRadius: 6, fontSize: 14, fontWeight: 600, cursor: "pointer" }}
                onClick={() => { setNavPanelOpen(false); startFollow(); }}
              >▶ {t("showcase.nav.startFollow")}</button>
              <button
                style={{ padding: "10px 12px", background: "#fff", color: "#5f6368", border: "1px solid #dadce0", borderRadius: 6, fontSize: 13, cursor: "pointer" }}
                onClick={() => { setFollowMode("demo"); setNavPanelOpen(false); startFollow(); }}
                title={t("showcase.nav.demoHint")}
              >🎬 {t("showcase.nav.demoBtn")}</button>
            </div>
          )}
          <ol style={styles.navSteps}>
            {navRoute.steps.map((s, i) => (
              <li key={i} style={styles.navStep}>
                <span style={styles.navStepIndex}>{i + 1}</span>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <div style={{ fontSize: 14, color: "#202124", lineHeight: 1.4 }}>{s.instruction[locale] ?? s.instruction["zh-TW"]}</div>
                  <div style={{ fontSize: 12, color: "#5f6368", marginTop: 2 }}>
                    {formatDistance(s.distance, locale)} · {formatDuration(s.duration, locale)}
                  </div>
                </div>
              </li>
            ))}
          </ol>
        </aside>
      )}

      {navMode && navRoute && !navPanelOpen && !followActive && (
        <button style={styles.navMiniBadge} onClick={() => setNavPanelOpen(true)}>
          🧭 {formatDuration(navRoute.duration, locale)} · {formatDistance(navRoute.distance, locale)}
        </button>
      )}

      {/* S6-C 跟隨導航：頂部大箭頭卡 */}
      {followActive && navRoute && !followArrived && (() => {
        const step = navRoute.steps[followStepIdx];
        const nextStep = navRoute.steps[Math.min(followStepIdx + 1, navRoute.steps.length - 1)];
        const distToNext = followPos ? haversine(followPos, nextStep.location) : step.distance;
        const instr = step.instruction[locale] ?? step.instruction["zh-TW"];
        const arrow = maneuverArrow(instr);
        return (
          <div style={styles.followHud}>
            <div style={styles.followArrow}>{arrow}</div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div style={{ fontSize: 20, fontWeight: 700, color: "#202124", lineHeight: 1.2 }}>
                {formatDistance(distToNext, locale)}
              </div>
              <div style={{ fontSize: 14, color: "#5f6368", marginTop: 2, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                {instr}
              </div>
            </div>
            <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
              <button
                style={{ ...styles.iconBtn, width: 32, height: 32, fontSize: 16, background: voiceOn ? "#e8f0fe" : "transparent" }}
                onClick={() => setVoiceOn((v) => !v)}
                title={voiceOn ? t("showcase.nav.voiceOff") : t("showcase.nav.voiceOn")}
              >{voiceOn ? "🔊" : "🔇"}</button>
              <button
                style={{ ...styles.iconBtn, width: 32, height: 32, fontSize: 16 }}
                onClick={() => { setFollowActive(false); stopFollow(); }}
                title={t("showcase.nav.stopFollow")}
              >✕</button>
            </div>
          </div>
        );
      })()}

      {/* 跟隨模式 chip：顯示 GPS or Demo + 偏離重算狀態 */}
      {followActive && !followArrived && (
        <div style={styles.followModeChip}>
          {rerouting
            ? <><span style={{ marginRight: 4 }}>🔄</span>{t("showcase.nav.rerouting")}</>
            : followMode === "gps" ? t("showcase.nav.modeGps") : t("showcase.nav.modeDemo")}
          {!rerouting && followError && followMode === "demo" && <span style={{ marginLeft: 6, opacity: 0.8 }}>· {t("showcase.nav.gpsFallback")}</span>}
        </div>
      )}

      {followArrived && (
        <div style={styles.followArrived}>
          🏁 {t("showcase.nav.arrived")}
          <button style={{ ...styles.iconBtn, marginLeft: 12 }} onClick={resetNav}>✕</button>
        </div>
      )}

      {/* S5 飛機層狀態 chip */}
      {showFlights && !selectedFlight && (
        <div style={styles.flightsChip}>
          {flightsError
            ? <>⚠ {t("showcase.flights.error")}: {flightsError}</>
            : <>✈ {t("showcase.flights.active")}: {flights.length} · opensky-network.org</>}
        </div>
      )}

      {/* F1 選中避難所卡（走 bulk circle layer 的彈卡）*/}
      {selectedShelter && (
        <aside style={styles.flightCard} role="dialog" aria-label="Shelter details">
          <div style={styles.flightCardHeader}>
            <div>
              {/* 2026-12-17 Wilson: 點擊時明確標示「避難所」類別、不要只顯示大樓名稱 */}
              <div style={{
                display: "inline-block",
                padding: "2px 8px",
                borderRadius: 4,
                background: selectedShelter.kind === "air_raid" ? "#ff6b35" : "#4a90e2",
                color: "#fff",
                fontSize: 11,
                fontWeight: 700,
                letterSpacing: 0.5,
                marginBottom: 4,
              }}>
                {selectedShelter.kind === "air_raid" ? "🛡 防空避難所" : "🏠 疏散避難所"}
              </div>
              <div style={{ fontSize: 16, fontWeight: 700, color: "#202124" }}>
                {selectedShelter.name["zh-TW"]}
              </div>
              <div style={{ fontSize: 12, color: "#5f6368", marginTop: 2 }}>
                {selectedShelter.city ?? ""}{selectedShelter.district ?? ""}
                {selectedShelter.shelterBuildingType ? ` · ${selectedShelter.shelterBuildingType}` : ""}
              </div>
            </div>
            <button style={styles.iconBtn} onClick={() => setSelectedShelter(null)} aria-label="close">✕</button>
          </div>
          <div style={{ padding: "10px 14px", fontSize: 13, color: "#3c4043", lineHeight: 1.5 }}>
            {selectedShelter.address && <div><b>📍 {t("showcase.card.address")}：</b>{selectedShelter.address["zh-TW"]}</div>}
            {selectedShelter.capacity ? <div><b>👥 {t("showcase.card.capacity")}：</b>{selectedShelter.capacity.toLocaleString()} 人</div> : null}
            <div style={{ marginTop: 6, fontSize: 11, color: "#80868b" }}>資料：臺北市政府警察局 · 防空避難設備位置</div>
          </div>
        </aside>
      )}

      {/* F1 資源清單 drawer（可查詢 6052 筆台北避難所 + 183 筆醫院）*/}
      {resourceListOpen && (
        <aside style={styles.resourceDrawer} role="dialog" aria-label="資源清單">
          <div style={styles.resourceHeader}>
            <div style={{ fontSize: 16, fontWeight: 700 }}>📋 {t("showcase.resources.title")}</div>
            <div style={{ display: "flex", gap: 6, alignItems: "center" }}>
              {resourceListTab === "shelter" && allShelters.length > 0 && (
                <button
                  style={{ ...styles.iconBtn, fontSize: 12, padding: "4px 8px", width: "auto" }}
                  onClick={() => downloadFhirBundle(allShelters, `lc1-shelters-${new Date().toISOString().slice(0, 10)}.fhir.json`)}
                  title="匯出 FHIR R4 Location Bundle（內部格式、不對外送）"
                  aria-label="Export FHIR"
                >
                  💊 FHIR
                </button>
              )}
              <button style={styles.iconBtn} onClick={() => setResourceListOpen(false)} aria-label="close">✕</button>
            </div>
          </div>
          <div style={styles.resourceTabs}>
            <button
              style={{ ...styles.resourceTab, ...(resourceListTab === "shelter" ? styles.resourceTabActive : {}) }}
              onClick={() => { setResourceListTab("shelter"); setResourceDistrictFilter(""); }}
            >
              🏠 {t("showcase.layer.shelter")} ({allShelters.length.toLocaleString()})
            </button>
            <button
              style={{ ...styles.resourceTab, ...(resourceListTab === "medical" ? styles.resourceTabActive : {}) }}
              onClick={() => { setResourceListTab("medical"); setResourceDistrictFilter(""); }}
            >
              🏥 {t("showcase.layer.medical")} ({allMedical.length.toLocaleString()})
            </button>
          </div>
          <div style={styles.resourceFilters}>
            <select
              style={styles.resourceSelect}
              value={resourceDistrictFilter}
              onChange={(e) => setResourceDistrictFilter(e.target.value)}
            >
              <option value="">{t("showcase.resources.allDistricts")}</option>
              {(() => {
                const list = resourceListTab === "shelter" ? allShelters : allMedical;
                const set = new Set<string>();
                for (const r of list) {
                  const d = ("district" in r && r.district) || ("city" in r && r.city) || "";
                  if (d) set.add(d as string);
                }
                return [...set].sort((a, b) => a.localeCompare(b, "zh-TW")).map((d) => (
                  <option key={d} value={d}>{d}</option>
                ));
              })()}
            </select>
            <input
              style={styles.resourceSearch}
              type="search"
              placeholder={t("showcase.resources.searchPlaceholder")}
              value={resourceSearch}
              onChange={(e) => setResourceSearch(e.target.value)}
            />
          </div>
          <div style={styles.resourceList}>
            {(() => {
              const q = resourceSearch.trim().toLowerCase();
              const list = resourceListTab === "shelter" ? allShelters : allMedical;
              const filtered = list.filter((r) => {
                if (resourceDistrictFilter) {
                  const d = ("district" in r && r.district) || ("city" in r && r.city) || "";
                  if (d !== resourceDistrictFilter) return false;
                }
                if (!q) return true;
                const name = r.name["zh-TW"].toLowerCase();
                const addr = (r.address?.["zh-TW"] ?? "").toLowerCase();
                return name.includes(q) || addr.includes(q);
              });
              const visibleList = filtered.slice(0, 200);
              if (visibleList.length === 0) {
                return <div style={{ padding: 16, color: "#80868b", fontSize: 13 }}>{t("showcase.resources.empty")}</div>;
              }
              return (
                <>
                  {visibleList.map((r) => (
                    <button
                      key={r.id}
                      style={styles.resourceItem}
                      onClick={() => {
                        mapRef.current?.easeTo({ center: [r.lng, r.lat], zoom: 17, duration: 800 });
                        if (resourceListTab === "shelter") setSelectedShelter(r as ShelterRecord);
                        else setSelectedPoi(r as Poi);
                        setResourceListOpen(false);  // 關 drawer 讓彈卡可見
                      }}
                    >
                      <div style={{ fontWeight: 600, fontSize: 13, color: "#202124" }}>{r.name["zh-TW"]}</div>
                      <div style={{ fontSize: 11, color: "#5f6368", marginTop: 2 }}>
                        {("district" in r && r.district) ? r.district + " · " : ""}
                        {r.address?.["zh-TW"] ?? ""}
                        {resourceListTab === "shelter" && "capacity" in r && (r as ShelterRecord).capacity
                          ? ` · 可容 ${(r as ShelterRecord).capacity!.toLocaleString()} 人` : ""}
                      </div>
                    </button>
                  ))}
                  {filtered.length > 200 && (
                    <div style={{ padding: "10px 14px", fontSize: 11, color: "#80868b", textAlign: "center" }}>
                      {locale === "en" ? `Showing first 200 of ${filtered.length.toLocaleString()} — refine filter / search` : `顯示前 200 筆、共 ${filtered.length.toLocaleString()} 筆、請縮小篩選或搜尋`}
                    </div>
                  )}
                </>
              );
            })()}
          </div>
          <div style={styles.resourceFoot}>
            {resourceListTab === "shelter"
              ? "資料：臺北市政府警察局 · 防空避難設備位置（data.taipei 政府開放授權）"
              : "資料：Wikidata SPARQL · 台灣醫療機構（CC0）"}
          </div>
        </aside>
      )}

      {/* S5 選中飛機卡 */}
      {selectedFlight && (
        <aside style={styles.flightCard} role="dialog" aria-label="Flight details">
          <div style={styles.flightCardHeader}>
            <div>
              <div style={{ fontSize: 18, fontWeight: 700, color: "#202124" }}>
                ✈ {selectedFlight.flight || selectedFlight.reg || selectedFlight.hex}
              </div>
              <div style={{ fontSize: 12, color: "#5f6368", marginTop: 2 }}>
                {selectedFlight.type ? `${t("showcase.flights.type")}: ${selectedFlight.type}` : ""}
                {selectedFlight.reg && selectedFlight.reg !== selectedFlight.flight ? ` · ${selectedFlight.reg}` : ""}
              </div>
            </div>
            <button style={styles.iconBtn} onClick={() => setSelectedFlight(null)} aria-label={t("showcase.action.close")}>✕</button>
          </div>
          <div style={styles.flightCardBody}>
            <div style={styles.flightStat}>
              <div style={styles.flightStatLabel}>{t("showcase.flights.alt")}</div>
              <div style={styles.flightStatValue}>{Math.round(selectedFlight.altFt).toLocaleString()} ft</div>
              <div style={styles.flightStatSub}>{Math.round(selectedFlight.altFt * 0.3048).toLocaleString()} m</div>
            </div>
            <div style={styles.flightStat}>
              <div style={styles.flightStatLabel}>{t("showcase.flights.speed")}</div>
              <div style={styles.flightStatValue}>{Math.round(selectedFlight.speedKnots)} kt</div>
              <div style={styles.flightStatSub}>{Math.round(selectedFlight.speedKnots * 1.852)} km/h</div>
            </div>
            <div style={styles.flightStat}>
              <div style={styles.flightStatLabel}>{t("showcase.flights.heading")}</div>
              <div style={styles.flightStatValue}>{Math.round(selectedFlight.trackDeg)}°</div>
              <div style={styles.flightStatSub}>{headingCompass(selectedFlight.trackDeg, locale)}</div>
            </div>
          </div>
          <div style={styles.flightCardFoot}>
            <a href={`https://globe.adsb.lol/?icao=${selectedFlight.hex}`} target="_blank" rel="noopener noreferrer" style={{ color: "#1a73e8", fontSize: 12 }}>
              adsb.lol › {selectedFlight.hex}
            </a>
          </div>
        </aside>
      )}
    </div>
  );
}

function dataSourceLabel(d: { medical: string; shelter: string }): string {
  const parts: string[] = [];
  if (d.medical === "wikidata") parts.push("醫院 Wikidata");
  else if (d.medical === "csv") parts.push("醫院 CSV");
  if (d.shelter === "taipei-opendata") parts.push("避難所 台北+新北+桃園 12,613 筆");
  else if (d.shelter === "csv") parts.push("避難所 CSV");
  return parts.join(" + ") || "mixed";
}

function headingCompass(deg: number, locale: ShowcaseLocale): string {
  const dirs = locale === "en"
    ? ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    : ["北", "東北", "東", "東南", "南", "西南", "西", "西北"];
  return dirs[Math.round((deg % 360) / 45) % 8];
}

function LegendRow({ glyph, color, label }: { glyph: string; color: string; label: string }) {
  return (
    <div style={styles.legendRow}>
      <span style={{ ...styles.legendDot, background: color }}>{glyph}</span>
      <span style={{ fontSize: 13, color: "#202124" }}>{label}</span>
    </div>
  );
}

const styles: Record<string, CSSProperties> = {
  root: {
    position: "fixed",
    inset: 0,
    overflow: "hidden",
    background: "#e8eaed",
    fontFamily: "system-ui, -apple-system, 'Segoe UI', Roboto, 'Noto Sans TC', sans-serif",
    zIndex: 9999,
  },
  mapContainer: { position: "absolute", inset: 0 },

  searchPill: {
    position: "absolute",
    top: 12,
    left: "50%",
    transform: "translateX(-50%)",
    width: "min(560px, 92vw)",
    height: 48,
    display: "flex",
    alignItems: "center",
    gap: 4,
    padding: "0 8px",
    background: "#fff",
    borderRadius: 24,
    boxShadow: "0 2px 6px rgba(0,0,0,0.16), 0 0 0 1px rgba(0,0,0,0.04)",
    zIndex: 20,
  },
  iconBtn: {
    width: 36,
    height: 36,
    border: "none",
    background: "transparent",
    borderRadius: 18,
    cursor: "pointer",
    fontSize: 18,
    color: "#5f6368",
  },
  searchInput: {
    flex: 1,
    minWidth: 0,
    border: "none",
    outline: "none",
    fontSize: 15,
    color: "#202124",
    padding: "0 6px",
    background: "transparent",
  },
  localeSelect: {
    height: 32,
    border: "none",
    background: "transparent",
    color: "#1a73e8",
    fontWeight: 500,
    cursor: "pointer",
    fontSize: 13,
  },

  demoBadge: {
    position: "absolute",
    top: 72,
    left: "50%",
    transform: "translateX(-50%)",
    background: "rgba(251, 188, 4, 0.95)",
    color: "#202124",
    fontSize: 12,
    fontWeight: 500,
    padding: "4px 12px",
    borderRadius: 12,
    zIndex: 15,
    boxShadow: "0 1px 3px rgba(0,0,0,0.12)",
  },

  toolbar: {
    position: "absolute",
    right: 12,
    bottom: 56,
    display: "flex",
    flexDirection: "column",
    gap: 8,
    zIndex: 10,
  },
  toolBtn: {
    width: 40,
    height: 40,
    borderRadius: 8,
    border: "none",
    background: "#fff",
    boxShadow: "0 1px 3px rgba(0,0,0,0.2)",
    cursor: "pointer",
    fontSize: 18,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    color: "#202124",
  },

  layerMenu: {
    position: "absolute",
    right: 60,
    bottom: 56,
    background: "#fff",
    borderRadius: 8,
    boxShadow: "0 2px 6px rgba(0,0,0,0.2)",
    padding: 6,
    display: "flex",
    flexDirection: "column",
    gap: 2,
    zIndex: 11,
    minWidth: 140,
  },
  layerMenuTitle: { fontSize: 12, color: "#5f6368", padding: "4px 8px", fontWeight: 500 },
  layerBtn: {
    padding: "8px 12px",
    border: "none",
    background: "transparent",
    textAlign: "left",
    cursor: "pointer",
    borderRadius: 4,
    fontSize: 14,
    color: "#202124",
  },
  layerBtnActive: { background: "#e8f0fe", color: "#1a73e8", fontWeight: 500 },

  navHint: {
    position: "absolute",
    top: 72,
    left: "50%",
    transform: "translateX(-50%)",
    background: "rgba(26,115,232,0.96)",
    color: "#fff",
    padding: "8px 16px",
    borderRadius: 20,
    fontSize: 13,
    fontWeight: 500,
    boxShadow: "0 2px 6px rgba(0,0,0,0.2)",
    zIndex: 18,
    maxWidth: "88vw",
    textAlign: "center",
  },
  navPanel: {
    position: "absolute",
    left: 12,
    bottom: 12,
    width: "min(380px, 94vw)",
    maxHeight: "60vh",
    background: "#fff",
    borderRadius: 12,
    boxShadow: "0 4px 16px rgba(0,0,0,0.2)",
    display: "flex",
    flexDirection: "column",
    overflow: "hidden",
    zIndex: 25,
  },
  navHeader: {
    display: "flex",
    alignItems: "center",
    justifyContent: "space-between",
    padding: "12px 14px",
    borderBottom: "1px solid #e8eaed",
    background: "#f8f9fa",
  },
  navProfileSelect: {
    height: 32,
    border: "1px solid #dadce0",
    borderRadius: 6,
    background: "#fff",
    color: "#202124",
    fontSize: 13,
    padding: "0 6px",
    cursor: "pointer",
  },
  navSteps: {
    listStyle: "none",
    padding: "6px 0",
    margin: 0,
    overflowY: "auto",
    flex: 1,
  },
  navStep: {
    display: "flex",
    gap: 10,
    padding: "10px 14px",
    borderBottom: "1px solid #f1f3f4",
    alignItems: "flex-start",
  },
  navStepIndex: {
    width: 22,
    height: 22,
    borderRadius: 11,
    background: "#1a73e8",
    color: "#fff",
    fontSize: 12,
    fontWeight: 700,
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  navMiniBadge: {
    position: "absolute",
    left: 12,
    bottom: 12,
    padding: "10px 16px",
    background: "#1a73e8",
    color: "#fff",
    border: "none",
    borderRadius: 24,
    fontSize: 14,
    fontWeight: 500,
    cursor: "pointer",
    boxShadow: "0 2px 6px rgba(0,0,0,0.3)",
    zIndex: 20,
  },

  // S2-I 快捷 filter chip row
  filterChips: {
    position: "absolute",
    top: 102,
    left: "50%",
    transform: "translateX(-50%)",
    display: "flex",
    gap: 8,
    zIndex: 16,
    maxWidth: "94vw",
    flexWrap: "wrap",
    justifyContent: "center",
  },

  // S6-C 跟隨導航頂部大箭頭卡（Google Maps 風）
  followHud: {
    position: "absolute",
    top: 12,
    left: "50%",
    transform: "translateX(-50%)",
    width: "min(540px, 94vw)",
    background: "#fff",
    borderRadius: 14,
    boxShadow: "0 4px 16px rgba(0,0,0,0.25)",
    padding: "14px 16px",
    display: "flex",
    alignItems: "center",
    gap: 14,
    zIndex: 30,
  },
  followArrow: {
    fontSize: 36,
    width: 56,
    height: 56,
    borderRadius: 12,
    background: "#1a73e8",
    color: "#fff",
    display: "flex",
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  followModeChip: {
    position: "absolute",
    top: 92,
    left: "50%",
    transform: "translateX(-50%)",
    padding: "4px 12px",
    background: "rgba(32,33,36,0.85)",
    color: "#fff",
    fontSize: 12,
    borderRadius: 12,
    zIndex: 29,
    fontWeight: 500,
  },
  // F1 資源清單 drawer
  resourceDrawer: {
    position: "absolute",
    top: 60,
    right: 12,
    width: "min(380px, 94vw)",
    maxHeight: "calc(100vh - 80px)",
    background: "#fff",
    borderRadius: 12,
    boxShadow: "0 4px 20px rgba(0,0,0,0.25)",
    display: "flex",
    flexDirection: "column",
    zIndex: 28,
    overflow: "hidden",
  },
  resourceHeader: { display: "flex", alignItems: "center", justifyContent: "space-between", padding: "12px 16px", borderBottom: "1px solid #e8eaed", background: "#f8f9fa" },
  resourceTabs: { display: "flex", borderBottom: "1px solid #e8eaed" },
  resourceTab: { flex: 1, padding: "10px 8px", fontSize: 13, background: "#fff", border: "none", borderBottom: "2px solid transparent", cursor: "pointer", color: "#5f6368" },
  resourceTabActive: { color: "#1a73e8", borderBottomColor: "#1a73e8", fontWeight: 600, background: "#f0f6ff" },
  resourceFilters: { display: "flex", gap: 8, padding: "10px 12px", borderBottom: "1px solid #e8eaed" },
  resourceSelect: { flex: "0 0 100px", padding: "6px 8px", fontSize: 12, border: "1px solid #dadce0", borderRadius: 6, background: "#fff" },
  resourceSearch: { flex: 1, padding: "6px 10px", fontSize: 13, border: "1px solid #dadce0", borderRadius: 6 },
  resourceList: { flex: 1, overflowY: "auto", minHeight: 160 },
  resourceItem: { display: "block", width: "100%", textAlign: "left", padding: "10px 14px", background: "#fff", border: "none", borderBottom: "1px solid #f1f3f4", cursor: "pointer" },
  resourceFoot: { padding: "8px 12px", fontSize: 10, color: "#80868b", background: "#f8f9fa", borderTop: "1px solid #e8eaed", textAlign: "center" },

  // S5 民航機 chip + card
  flightsChip: {
    position: "absolute",
    bottom: 12,
    right: 60,
    padding: "6px 12px",
    background: "rgba(26,115,232,0.92)",
    color: "#fff",
    fontSize: 12,
    fontWeight: 500,
    borderRadius: 14,
    zIndex: 19,
    boxShadow: "0 2px 6px rgba(0,0,0,0.2)",
  },
  flightCard: {
    position: "absolute",
    right: 60,
    bottom: 56,
    width: "min(360px, 94vw)",
    background: "#fff",
    borderRadius: 12,
    boxShadow: "0 4px 16px rgba(0,0,0,0.25)",
    overflow: "hidden",
    zIndex: 28,
  },
  flightCardHeader: {
    display: "flex",
    alignItems: "flex-start",
    justifyContent: "space-between",
    padding: "14px 16px",
    borderBottom: "1px solid #e8eaed",
    background: "#f8f9fa",
  },
  flightCardBody: {
    display: "grid",
    gridTemplateColumns: "repeat(3, 1fr)",
    gap: 8,
    padding: "14px 16px",
  },
  flightStat: { display: "flex", flexDirection: "column", gap: 2, textAlign: "center" },
  flightStatLabel: { fontSize: 11, color: "#5f6368", textTransform: "uppercase", letterSpacing: 0.4 },
  flightStatValue: { fontSize: 16, fontWeight: 700, color: "#202124" },
  flightStatSub: { fontSize: 11, color: "#80868b" },
  flightCardFoot: { padding: "10px 16px", borderTop: "1px solid #e8eaed", background: "#f8f9fa" },

  followArrived: {
    position: "absolute",
    top: "40%",
    left: "50%",
    transform: "translateX(-50%)",
    background: "#0f9d58",
    color: "#fff",
    padding: "20px 28px",
    borderRadius: 16,
    fontSize: 20,
    fontWeight: 700,
    boxShadow: "0 8px 24px rgba(0,0,0,0.4)",
    zIndex: 40,
    display: "flex",
    alignItems: "center",
  },

  drawer: {
    position: "absolute",
    top: 0,
    left: 0,
    bottom: 0,
    width: "min(340px, 88vw)",
    background: "#fff",
    boxShadow: "2px 0 8px rgba(0,0,0,0.1)",
    zIndex: 30,
    display: "flex",
    flexDirection: "column",
  },
  drawerHeader: {
    padding: "14px 16px",
    borderBottom: "1px solid #dadce0",
    display: "flex",
    justifyContent: "space-between",
    alignItems: "flex-start",
    gap: 8,
  },
  drawerBody: { padding: 16, overflow: "auto", flex: 1 },
  drawerSectionTitle: { fontSize: 12, color: "#5f6368", fontWeight: 500, textTransform: "uppercase", letterSpacing: 0.5, marginBottom: 8, marginTop: 4 },
  hr: { border: "none", borderTop: "1px solid #dadce0", margin: "16px 0" },

  toggleRow: { display: "flex", alignItems: "center", gap: 10, padding: "6px 0", fontSize: 14, color: "#202124", cursor: "pointer" },
  dot: { width: 10, height: 10, borderRadius: 5, display: "inline-block" },

  legendRow: { display: "flex", alignItems: "center", gap: 10, padding: "4px 0" },
  legendDot: {
    width: 22,
    height: 22,
    borderRadius: 11,
    color: "#fff",
    display: "inline-flex",
    alignItems: "center",
    justifyContent: "center",
    fontSize: 11,
    border: "2px solid #fff",
    boxShadow: "0 1px 2px rgba(0,0,0,0.2)",
  },
};

export default EmergencyMapShell;
