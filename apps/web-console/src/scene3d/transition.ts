import type { MotionPreference, Scene3DState } from "./model";

export type FloorTransition = { fromFloor: string; toFloor: string; direction: "up" | "down" | "same"; durationMs: number; easing: "ease-out" | "instant" };

export function floorTransition(state: Scene3DState, fromFloor: string, toFloor: string): FloorTransition {
  const direction = fromFloor === toFloor ? "same" : toFloor.localeCompare(fromFloor, undefined, { numeric: true }) > 0 ? "up" : "down";
  if (!state.enabled || state.motion === "reduced" || direction === "same") return { fromFloor, toFloor, direction, durationMs: 0, easing: "instant" };
  const durationMs = state.quality === "high" ? 800 : state.quality === "low" ? 400 : 650;
  return { fromFloor, toFloor, direction, durationMs, easing: "ease-out" };
}

export function motionPreference(reducedMotion: boolean): MotionPreference {
  return reducedMotion ? "reduced" : "full";
}
