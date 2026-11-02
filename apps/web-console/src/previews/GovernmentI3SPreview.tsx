import { useEffect, useRef, useState } from "react";
import * as Cesium from "cesium";
import "cesium/Build/Cesium/Widgets/widgets.css";

const I3S_LAYER_URL = "https://www.historygis.udd.gov.taipei/arcgis/rest/services/Hosted/LOD1_2025/SceneServer/layers/0";
const CESIUM_BASE_URL = "https://cdn.jsdelivr.net/npm/cesium@1.146.0/Build/Cesium/";

type ModelStatus = "loading" | "ready" | "error";

export function GovernmentI3SPreview() {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [status, setStatus] = useState<ModelStatus>("loading");

  useEffect(() => {
    if (!containerRef.current) return;
    (window as Window & { CESIUM_BASE_URL?: string }).CESIUM_BASE_URL = CESIUM_BASE_URL;
    const viewer = new Cesium.Viewer(containerRef.current, {
      baseLayer: false,
      terrainProvider: new Cesium.EllipsoidTerrainProvider(),
      animation: false,
      timeline: false,
      geocoder: false,
      homeButton: false,
      sceneModePicker: false,
      navigationHelpButton: false,
      fullscreenButton: false,
      infoBox: false,
      selectionIndicator: false,
      baseLayerPicker: false,
      shadows: false,
    });
    viewer.scene.backgroundColor = Cesium.Color.fromCssColorString("#edf4fb");
    viewer.camera.setView({
      destination: Cesium.Cartesian3.fromDegrees(121.5645, 25.0339, 4200),
      orientation: { heading: Cesium.Math.toRadians(-12), pitch: Cesium.Math.toRadians(-42), roll: 0 },
    });

    let disposed = false;
    Cesium.I3SDataProvider.fromUrl(I3S_LAYER_URL, {})
      .then((provider) => {
        if (disposed) return;
        viewer.scene.primitives.add(provider);
        setStatus("ready");
      })
      .catch(() => {
        if (!disposed) setStatus("error");
      });
    return () => {
      disposed = true;
      viewer.destroy();
    };
  }, []);

  return <div className="showcase-i3s-map" aria-label="臺北市政府免費3D積木模型"><div ref={containerRef} className="showcase-i3s-map-canvas" /><div className={`showcase-i3s-status ${status}`}>{status === "ready" ? "政府3D模型已連線" : status === "loading" ? "正在連線政府3D模型…" : "3D服務暫時無法連線"}</div><div className="showcase-i3s-note">CesiumJS 開源渲染器 · 臺北市政府 I3S · 台北101示範位置</div></div>;
}
