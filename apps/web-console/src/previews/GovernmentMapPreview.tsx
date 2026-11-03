import { lazy, Suspense, useEffect, useRef, useState } from "react";
import maplibregl, { type Map as MapLibreMap, type StyleSpecification } from "maplibre-gl";
import { Protocol } from "pmtiles";
import "maplibre-gl/dist/maplibre-gl.css";

const GovernmentI3SPreview = lazy(() => import("./GovernmentI3SPreview.tsx").then((module) => ({ default: module.GovernmentI3SPreview })));

let protocolRegistered = false;
function ensurePmtilesProtocol() {
  if (!protocolRegistered) {
    maplibregl.addProtocol("pmtiles", new Protocol().tile);
    protocolRegistered = true;
  }
}

function buildTaipeiStyle(): StyleSpecification {
  const sourceUrl = `pmtiles://${window.location.origin}/basemap/taiwan.pmtiles`;
  const nameExpr: unknown = ["coalesce", ["get", "name:zh-Hant"], ["get", "name:zh"], ["get", "name"], ["get", "name:en"]];
  return {
    version: 8 as const,
    glyphs: `${window.location.origin}/fonts/{fontstack}/{range}.pbf`,
    sources: { omt: { type: "vector" as const, url: sourceUrl, attribution: "© OpenMapTiles © OpenStreetMap contributors" } },
    layers: [
      { id: "background", type: "background" as const, paint: { "background-color": "#eef4f7" } },
      { id: "landcover", type: "fill" as const, source: "omt", "source-layer": "landcover", paint: { "fill-color": "#e7f0e8" } },
      { id: "park", type: "fill" as const, source: "omt", "source-layer": "park", paint: { "fill-color": "#dbeedc" } },
      { id: "water", type: "fill" as const, source: "omt", "source-layer": "water", paint: { "fill-color": "#cfe8f7" } },
      { id: "building", type: "fill" as const, source: "omt", "source-layer": "building", minzoom: 13, paint: { "fill-color": "#dce4e9", "fill-opacity": 0.82 } },
      { id: "road", type: "line" as const, source: "omt", "source-layer": "transportation", paint: { "line-color": "#ffffff", "line-width": ["interpolate", ["linear"], ["zoom"], 12, 1, 17, 6] } },
      { id: "road-major", type: "line" as const, source: "omt", "source-layer": "transportation", filter: ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary"]]], paint: { "line-color": "#f3c47d", "line-width": ["interpolate", ["linear"], ["zoom"], 12, 2, 17, 9] } },
      { id: "road-label", type: "symbol" as const, source: "omt", "source-layer": "transportation_name", minzoom: 14, layout: { "symbol-placement": "line", "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": 11 }, paint: { "text-color": "#4d6878", "text-halo-color": "#ffffff", "text-halo-width": 1.4 } },
    ],
  } as StyleSpecification;
}

export function GovernmentMapPreview() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [view, setView] = useState<"model" | "map">("model");
  const [scene, setScene] = useState<"taipei" | "kaohsiung">("taipei");

  useEffect(() => {
    if (view !== "map" || !containerRef.current) return;
    ensurePmtilesProtocol();
    const map = new maplibregl.Map({ container: containerRef.current, style: buildTaipeiStyle(), center: [121.5645, 25.0339], zoom: 15.1, pitch: 35, bearing: -12, attributionControl: {} });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), "top-right");
    const marker = new maplibregl.Marker({ color: "#1a73e8" }).setLngLat([121.5645, 25.0339]).setPopup(new maplibregl.Popup({ offset: 16 }).setText("台北101（示範定位點）")).addTo(map);
    return () => { marker.remove(); map.remove(); mapRef.current = null; };
  }, [view]);

return <div className="showcase-live-map" aria-label="臺北與高雄免費地圖與政府3D模型"><div className="showcase-map-view-toggle" role="group" aria-label="3D／2D 視圖"><button type="button" className={view === "model" ? "selected" : ""} onClick={() => setView("model")}>3D</button><button type="button" className={view === "map" ? "selected" : ""} onClick={() => setView("map")}>2D</button><select aria-label="選擇政府 3D 城市" value={scene} onChange={(event) => setScene(event.target.value as "taipei" | "kaohsiung")}><option value="taipei">臺北 101</option><option value="kaohsiung">高雄</option></select></div>{view === "model" ? <Suspense fallback={<div className="showcase-i3s-loading">正在載入 3D 渲染器…</div>}><GovernmentI3SPreview scene={scene} /></Suspense> : <><div ref={containerRef} className="showcase-live-map-canvas" /><div className="showcase-live-map-badge">免費底圖 · OpenMapTiles／OpenStreetMap</div><div className="showcase-live-map-note">道路、建築與地名底圖；3D模型可切回上方政府圖層。</div></>}</div>;
}
