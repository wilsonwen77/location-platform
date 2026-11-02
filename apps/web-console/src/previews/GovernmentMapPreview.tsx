import { useEffect, useRef } from "react";
import maplibregl, { type Map as MapLibreMap, type StyleSpecification } from "maplibre-gl";
import { Protocol } from "pmtiles";
import "maplibre-gl/dist/maplibre-gl.css";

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

  useEffect(() => {
    if (!containerRef.current) return;
    ensurePmtilesProtocol();
    const map = new maplibregl.Map({ container: containerRef.current, style: buildTaipeiStyle(), center: [121.5645, 25.0339], zoom: 15.1, pitch: 35, bearing: -12, attributionControl: {} });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: true }), "top-right");
    const marker = new maplibregl.Marker({ color: "#1a73e8" }).setLngLat([121.5645, 25.0339]).setPopup(new maplibregl.Popup({ offset: 16 }).setText("台北101（示範定位點）")).addTo(map);
    return () => { marker.remove(); map.remove(); mapRef.current = null; };
  }, []);

  return <div className="showcase-live-map" aria-label="台北101免費地圖底圖"><div ref={containerRef} className="showcase-live-map-canvas" /><div className="showcase-live-map-badge">免費底圖 · OpenMapTiles／OpenStreetMap</div><div className="showcase-live-map-note">目前為街道與建築底圖；政府3D積木模型另行載入。</div></div>;
}
