import type { MotionPreference, Scene3DState } from "./model";

export type FloorTransition = { fromFloor: string; toFloor: string; durationMs: number; easing: "ease-out" | "instant" };

export function floorTransition(state: Scene3DState, fromFloor: string, toFloor: string): FloorTransition {
  if (!state.enabled || state.motion === "reduced") return { fromFloor, toFloor, durationMs: 0, easing: "instant" };
  return { fromFloor, toFloor, durationMs: 650, easing: "ease-out" };
}

export function motionPreference(reducedMotion: boolean): MotionPreference {
  return reducedMotion ? "reduced" : "full";
}
