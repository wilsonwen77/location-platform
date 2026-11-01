import type { SceneConfig } from "./model.ts";
export type ScenePanel = "map" | "facility" | "safety" | "navigation" | "assets" | "inventory" | "handover" | "patients" | "residents" | "family" | "members" | "airspace" | "risk" | "resources" | "civildef";
export function visibleScenePanels(config: SceneConfig): ScenePanel[] {
  const panels = [...config.enabledPanels] as ScenePanel[];
  const add = (panel: ScenePanel) => { if (!panels.includes(panel)) panels.push(panel); };
  add("map");
  if (config.featureFlags.safety) add("safety");
  if (config.featureFlags.navigation) add("navigation");
  if (config.featureFlags.inventory) add("inventory");
  if (config.featureFlags.civilDefense) add("civildef");
  return panels;
}
