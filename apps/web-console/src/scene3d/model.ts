export type MotionPreference = "full" | "reduced";
export type Scene3DQuality = "low" | "balanced" | "high";
export type Scene3DState = { enabled: boolean; motion: MotionPreference; assetReady: boolean; fallback: "2d" | "3d"; quality: Scene3DQuality; startupAnimation: boolean };

export function resolveScene3D(enabled: boolean, motion: MotionPreference, assetReady: boolean, quality: Scene3DQuality = "balanced"): Scene3DState {
  const allowed = enabled && motion === "full" && assetReady;
  return { enabled: allowed, motion, assetReady, fallback: allowed ? "3d" : "2d", quality, startupAnimation: allowed && quality !== "low" };
}
