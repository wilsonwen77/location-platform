import { useEffect, useRef, useState } from "react";
const ARCGIS_JS_URL = "https://js.arcgis.com/4.32/";

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- ArcGIS SDK 動態載入 module，無官方型別。
type ArcGisRequire = (modules: string[], onLoad: (...modules: any[]) => void, onError?: (error: unknown) => void) => void;
declare global {
  interface Window {
    require?: ArcGisRequire;
  }
}

let arcGisLoader: Promise<ArcGisRequire> | null = null;
function loadArcGis(): Promise<ArcGisRequire> {
  if (window.require) return Promise.resolve(window.require);
  if (arcGisLoader) return arcGisLoader;
  arcGisLoader = new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = ARCGIS_JS_URL;
    script.async = true;
    script.onload = () => window.require ? resolve(window.require) : reject(new Error("ArcGIS loader 未提供 require"));
    script.onerror = () => reject(new Error("ArcGIS Maps SDK 載入失敗"));
    document.head.appendChild(script);
    if (!document.querySelector('link[data-location-arcgis-css="true"]')) {
      const link = document.createElement("link");
      link.rel = "stylesheet";
      link.href = `${ARCGIS_JS_URL}esri/themes/light/main.css`;
      link.dataset.locationArcgisCss = "true";
      document.head.appendChild(link);
    }
  });
  return arcGisLoader;
}

type ModelStatus = "loading" | "ready" | "error";
type GovernmentScene = "taipei" | "kaohsiung";

const SCENES: Record<GovernmentScene, { layerUrl: string; title: string; label: string; camera: { longitude: number; latitude: number; z: number; tilt: number; heading: number } }> = {
  taipei: {
    layerUrl: "https://www.historygis.udd.gov.taipei/arcgis/rest/services/Hosted/LOD1_2025/SceneServer/layers/0",
    title: "臺北市政府 3D 積木模型",
    label: "臺北市政府 I3S · 台北101示範位置",
    camera: { longitude: 121.5645, latitude: 25.0339, z: 1200, tilt: 68, heading: -12 },
  },
  kaohsiung: {
    layerUrl: "https://i3s.nlsc.gov.tw/building/i3s/SceneServer/layers/4",
    title: "國土測繪中心高雄 3D 建物模型",
    label: "國土測繪中心 I3S · 高雄示範位置",
    camera: { longitude: 120.3014, latitude: 22.6273, z: 1800, tilt: 65, heading: -18 },
  },
};

export function GovernmentI3SPreview({ scene = "taipei" }: { scene?: GovernmentScene }) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<ModelStatus>("loading");
  const config = SCENES[scene];

  useEffect(() => {
    if (!containerRef.current) return;
    let disposed = false;
    let sceneView: { destroy: () => void } | undefined;
    loadArcGis()
      .then((require) => new Promise<void>((resolve, reject) => {
        require(["esri/Map", "esri/views/SceneView", "esri/layers/SceneLayer"], (Map, SceneView, SceneLayer) => {
          try {
            const layer = new SceneLayer({ url: config.layerUrl, title: config.title });
            const map = new Map({ basemap: "gray-vector", ground: "world-elevation", layers: [layer] });
            sceneView = new SceneView({
              container: containerRef.current,
              map,
              qualityProfile: "low",
              camera: { position: config.camera, tilt: config.camera.tilt, heading: config.camera.heading },
              environment: { starsEnabled: false, atmosphereEnabled: false },
            });
            layer.when(() => { if (!disposed) setStatus("ready"); resolve(); }, (error: unknown) => reject(error));
          } catch (error) {
            reject(error);
          }
        }, reject);
      }))
      .catch(() => { if (!disposed) setStatus("error"); });
    return () => {
      disposed = true;
      sceneView?.destroy();
    };
  }, [config]);

  return <div className="showcase-i3s-map" aria-label={`${config.title}免費3D積木模型`}><div ref={containerRef} className="showcase-i3s-map-canvas" /><div className={`showcase-i3s-status ${status}`}>{status === "ready" ? "政府3D模型已連線" : status === "loading" ? "正在連線政府3D模型…" : "3D服務暫時無法連線"}</div><div className="showcase-i3s-note">ArcGIS Maps SDK · {config.label}</div></div>;
}
