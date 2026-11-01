import type { SceneConfig } from "./model.ts";
export type ScenePanel = "map" | "facility" | "safety" | "navigation" | "civildef";
export function visibleScenePanels(config: SceneConfig): ScenePanel[] {
  const panels: ScenePanel[] = ["map", "facility"];
  if (config.featureFlags.safety) panels.push("safety");
  if (config.featureFlags.navigation) panels.push("navigation");
  if (config.featureFlags.civilDefense) panels.push("civildef");
  return panels;
}
