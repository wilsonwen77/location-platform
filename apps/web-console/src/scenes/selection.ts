import { getSceneConfig, type SceneCode, type SceneConfig } from "./model.ts";

export type SceneSelection = { active: SceneCode; config: SceneConfig };

export function selectScene(code: SceneCode): SceneSelection {
  return { active: code, config: getSceneConfig(code) };
}

export function canShowPanel(selection: SceneSelection, panel: string): boolean {
  return selection.config.enabledPanels.includes(panel);
}
