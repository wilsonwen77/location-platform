import type { Scene3DState } from "./model.ts";
export function Scene3DStatus({ state }: { state: Scene3DState }) {
  const text = state.fallback === "3d" ? "3D 預覽已啟用" : state.motion === "reduced" ? "已依偏好停用動畫" : "目前使用 2D 預覽";
  return <span aria-label="3D 狀態" data-mode={state.fallback}>{text}</span>;
}
