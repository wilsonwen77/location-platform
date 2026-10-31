import { useCallback, useEffect, useRef, useState } from "react";
import maplibregl, { type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { Protocol } from "pmtiles";
import { CivilDefApi, CivilDefApiProblem } from "./api";
import { loadColor, loadLabel, type EvacPlan, type ShelterUtil } from "./model";

maplibregl.addProtocol("pmtiles", new Protocol().tile);

// 自架向量暗色底圖（與 COP 同調；PMTiles 台灣＋外島）。缺底圖時仍以深底呈現、資料層照畫。
function buildBaseStyle(): StyleSpecification {
  const pmUrl = `pmtiles://${window.location.origin}/basemap/taiwan.pmtiles`;
  const nameExpr: unknown = ["coalesce", ["get", "name:zh-Hant"], ["get", "name:zh"], ["get", "name"]];
  return {
    version: 8,
    glyphs: `${window.location.origin}/fonts/{fontstack}/{range}.pbf`,
    sources: { omt: { type: "vector", url: pmUrl } },
    layers: [
      { id: "bg", type: "background", paint: { "background-color": "#070b11" } },
      { id: "water", type: "fill", source: "omt", "source-layer": "water", paint: { "fill-color": "#0a1f2e" } },
      { id: "road", type: "line", source: "omt", "source-layer": "transportation", paint: { "line-color": "#17293a", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 0.5, 14, 2] } },
      { id: "road-major", type: "line", source: "omt", "source-layer": "transportation", filter: ["in", ["get", "class"], ["literal", ["motorway", "trunk", "primary"]]], paint: { "line-color": "#185563", "line-width": ["interpolate", ["linear"], ["zoom"], 6, 1, 14, 4] } },
      { id: "boundary", type: "line", source: "omt", "source-layer": "boundary", filter: ["<=", ["get", "admin_level"], 4], paint: { "line-color": "rgba(0,194,224,0.35)", "line-width": 1, "line-dasharray": [2, 2] } },
      { id: "place-label", type: "symbol", source: "omt", "source-layer": "place", layout: { "text-field": nameExpr, "text-font": ["NotoSans-Regular"], "text-size": ["interpolate", ["linear"], ["zoom"], 6, 11, 12, 15] }, paint: { "text-color": "#cfe3ee", "text-halo-color": "#05101a", "text-halo-width": 1.6 } },
    ] as StyleSpecification["layers"],
  };
}

// 以多邊形近似威脅影響圓（demo 視覺；非精確測地）。
function circlePolygon(lat: number, lng: number, radiusKm: number, steps = 64): number[][] {
  const coords: number[][] = [];
  const dLat = radiusKm / 110.574;
  const dLng = radiusKm / (111.320 * Math.cos((lat * Math.PI) / 180) || 1);
  for (let i = 0; i <= steps; i++) {
    const t = (i / steps) * 2 * Math.PI;
    coords.push([lng + dLng * Math.cos(t), lat + dLat * Math.sin(t)]);
  }
  return coords;
}

interface Props {
  token: string;
  siteIds: string[];
}

const EMPTY_FC = { type: "FeatureCollection" as const, features: [] as unknown[] };

export function CivilDefDemo({ token }: Props) {
  const mapRef = useRef<maplibregl.Map | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [ready, setReady] = useState(false);
  const [plan, setPlan] = useState<EvacPlan | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [radiusKm, setRadiusKm] = useState(3);
  const [supplyBudget, setSupplyBudget] = useState(10);

  // 初始化地圖一次。
  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: buildBaseStyle(),
      center: [120.95, 23.8],
      zoom: 6.6,
      attributionControl: false,
    });
    mapRef.current = map;
    map.on("load", () => {
      map.addSource("impact", { type: "geojson", data: EMPTY_FC as never });
      map.addLayer({ id: "impact-fill", type: "fill", source: "impact", paint: { "fill-color": "#ff5a52", "fill-opacity": 0.12 } });
      map.addLayer({ id: "impact-line", type: "line", source: "impact", paint: { "line-color": "#ff5a52", "line-width": 1.5, "line-dasharray": [2, 2] } });
      map.addSource("shelters", { type: "geojson", data: EMPTY_FC as never });
      map.addLayer({
        id: "shelters-pt", type: "circle", source: "shelters",
        paint: {
          "circle-radius": ["interpolate", ["linear"], ["get", "cap"], 0, 4, 500, 8, 3000, 14],
          "circle-color": ["get", "color"],
          "circle-opacity": 0.85,
          "circle-stroke-color": "#05101a", "circle-stroke-width": 1,
        },
      });
      map.addSource("supply", { type: "geojson", data: EMPTY_FC as never });
      map.addLayer({
        id: "supply-pt", type: "circle", source: "supply",
        paint: { "circle-radius": 7, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#ffba08", "circle-stroke-width": 2.5 },
      });
      setReady(true);
    });
    return () => { map.remove(); mapRef.current = null; };
  }, []);

  // 把計畫畫到地圖。
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !ready || !plan) return;
    const shelters = plan.shelter_utilization;
    const byId: Record<string, ShelterUtil> = {};
    for (const s of shelters) byId[s.shelter_id] = s;
    const shelterSource = map.getSource("shelters") as maplibregl.GeoJSONSource | undefined;
    if (shelterSource) {
      shelterSource.setData({
        type: "FeatureCollection",
        features: shelters.map((s) => ({
          type: "Feature",
          geometry: { type: "Point", coordinates: [s.lng, s.lat] },
          properties: { color: loadColor(s.utilization), cap: s.capacity, id: s.shelter_id },
        })),
      } as never);
    }
    const supplySource = map.getSource("supply") as maplibregl.GeoJSONSource | undefined;
    if (supplySource) {
      supplySource.setData({
        type: "FeatureCollection",
        features: plan.rescue_supply_prepositioning
          .map((p) => byId[p.shelter_id])
          .filter((s): s is ShelterUtil => !!s)
          .map((s) => ({ type: "Feature", geometry: { type: "Point", coordinates: [s.lng, s.lat] }, properties: {} })),
      } as never);
    }
    if (plan.impact) {
      const { lat, lng, radius_km } = plan.impact;
      const impactSource = map.getSource("impact") as maplibregl.GeoJSONSource | undefined;
      if (impactSource) {
        impactSource.setData({
          type: "FeatureCollection",
          features: [{ type: "Feature", geometry: { type: "Polygon", coordinates: [circlePolygon(lat, lng, radius_km)] }, properties: {} }],
        } as never);
      }
      map.easeTo({ center: [lng, lat], zoom: Math.max(9, 12 - radius_km), duration: 600 });
    }
  }, [plan, ready]);

  const run = useCallback(async () => {
    setBusy(true); setError(null);
    try {
      const api = new CivilDefApi(token);
      // 首次用後端預設威脅中心（避難所質心）；之後調整半徑時，沿用上次中心＋新半徑重算。
      const req: { supply_budget: number; impact?: { lat: number; lng: number; radius_km: number } } = { supply_budget: supplyBudget };
      if (plan?.impact) req.impact = { lat: plan.impact.lat, lng: plan.impact.lng, radius_km: radiusKm };
      const result = await api.evacPlan(req);
      setPlan(result);
    } catch (err) {
      if (err instanceof CivilDefApiProblem) {
        setError(`${err.code}：${err.message}${err.traceId ? `（追蹤碼 ${err.traceId}）` : ""}`);
      } else {
        setError(err instanceof Error ? err.message : "發生未預期錯誤");
      }
      setPlan(null);
    } finally {
      setBusy(false);
    }
  }, [token, radiusKm, supplyBudget]);

  const cmp = plan?.comparison_ai_vs_naive;
  const gap = plan?.air_defense_capacity_gap;

  return (
    <section className="civildef">
      <div className="civildef-controls">
        <div className="section-heading"><span>民防疏散 AI 演示</span><strong>{plan?.data_source?.realdata ? "真實資料" : "示範資料"}</strong></div>
        <p className="cop-note">純民防：疏散／防空避難／救難配備最佳化（無武器/火控）。人口為{plan?.data_source?.realdata ? "真實 WorldPop 網格" : "合成示範"}，威脅範圍為示意情境。</p>
        <div className="civildef-params">
          <label>威脅半徑(km)<input type="number" min={1} max={50} value={radiusKm} onChange={(e) => setRadiusKm(Number(e.target.value) || 3)} /></label>
          <label>救難配備點<input type="number" min={1} max={100} value={supplyBudget} onChange={(e) => setSupplyBudget(Number(e.target.value) || 10)} /></label>
          <button className="button primary" onClick={run} disabled={busy}>{busy ? "試算中…" : "▶ 執行疏散試算"}</button>
        </div>
        {error && <div className="status-message danger" role="status">{error}</div>}
      </div>

      <div className="civildef-stage">
        <div className="civildef-map" ref={containerRef} />
        <aside className="civildef-panel" aria-label="疏散試算結果">
          {!plan ? (
            <div className="empty-state large"><b>尚未試算</b><span>按「執行疏散試算」，AI 會算出容量感知的疏散分配，並與「就近分配」對比精準度。</span></div>
          ) : (
            <>
              <div className="civildef-hero">
                <span className="civildef-hero-label">AI 相對就近 消除超載</span>
                <strong className="civildef-hero-num">{cmp?.overcrowding_avoided.toLocaleString()}</strong>
                <span className="civildef-hero-sub">人（就近分配會塞爆 {cmp?.naive_overcrowding.toLocaleString()} 人；AI 容量硬約束 {cmp?.ai_overcrowding} 人）</span>
              </div>
              <dl className="civildef-metrics">
                <div><dt>影響範圍人口</dt><dd>{plan.population_in_impact.toLocaleString()}</dd></div>
                <div><dt>負載均衡（越低越均）</dt><dd>AI {cmp?.ai_util_stddev} ｜ 就近 {cmp?.naive_util_stddev}{cmp?.util_balance_improved ? " ✓AI 較均" : ""}</dd></div>
                <div><dt>最遠疏散距離</dt><dd>AI {cmp?.ai_max_distance_km} km ｜ 就近 {cmp?.naive_max_distance_km} km</dd></div>
                <div><dt>疏散時間(最長/平均)</dt><dd>{plan.evacuation.max_evac_minutes} / {plan.evacuation.avg_evac_minutes} 分</dd></div>
                <div><dt>未安置(容量真不足)</dt><dd>{plan.evacuation.unplaced_total.toLocaleString()} 人</dd></div>
              </dl>
              {gap && (
                <div className="civildef-gap">
                  <div className="section-heading"><span>防空容量缺口</span><strong>{gap.gap > 0 ? `缺 ${gap.gap.toLocaleString()}` : `足 +${gap.surplus.toLocaleString()}`}</strong></div>
                  <p className="cop-note">需求 {gap.demand.toLocaleString()} ｜ 避難所總容量 {gap.capacity.toLocaleString()}</p>
                </div>
              )}
              <div className="civildef-supply">
                <div className="section-heading"><span>救難配備預置</span><strong>{plan.rescue_supply_prepositioning.length} 點</strong></div>
                <ul>
                  {plan.rescue_supply_prepositioning.slice(0, 6).map((p) => (
                    <li key={p.shelter_id}><span className="supply-dot" />{p.shelter_id.slice(0, 10)}… <b>{p.units}</b> 份</li>
                  ))}
                </ul>
              </div>
              <div className="civildef-legend">
                <span><i style={{ background: loadColor(0.3) }} />{loadLabel(0.3)}</span>
                <span><i style={{ background: loadColor(0.9) }} />{loadLabel(0.9)}</span>
                <span><i style={{ background: loadColor(1.2) }} />{loadLabel(1.2)}</span>
                <span><i style={{ border: "2px solid #ffba08", background: "transparent" }} />救難配備點</span>
              </div>
              {plan.congestion && <p className="cop-note">壅塞來源：{plan.congestion.source}（{plan.congestion.note}）</p>}
            </>
          )}
        </aside>
      </div>
    </section>
  );
}
