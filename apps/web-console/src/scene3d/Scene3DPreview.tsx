import type { Scene3DState } from "./model";
import { floorTransition } from "./transition";

export function Scene3DPreview({ state, floor, nextFloor }: { state: Scene3DState; floor: string; nextFloor?: string }) {
  const transition = nextFloor ? floorTransition(state, floor, nextFloor) : null;
  return <section aria-label="3D 樓層預覽" data-render-mode={state.fallback} data-duration-ms={transition?.durationMs ?? 0} data-transition-direction={transition?.direction ?? "same"} data-startup-animation={state.startupAnimation ? "on" : "off"}>
    <strong>{state.fallback === "3d" ? "3D 預覽" : "2D 保守模式"}</strong>
    <span>{floor}{nextFloor ? ` → ${nextFloor}` : ""}</span>
    {state.fallback !== "3d" && <small>目前使用穩定的 2D 顯示，未載入或未啟用 3D。</small>}
  </section>;
}
