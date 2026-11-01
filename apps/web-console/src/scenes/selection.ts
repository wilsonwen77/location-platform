import { getSceneConfig, type SceneCode, type SceneConfig } from "./model.ts";

export type SceneSelection = { active: SceneCode; config: SceneConfig };

export function selectScene(code: SceneCode): SceneSelection {
  return { active: code, config: getSceneConfig(code) };
}

export function canShowPanel(selection: SceneSelection, panel: string): boolean {
  return selection.config.enabledPanels.includes(panel);
}

export function sceneSwitcherView(active: SceneCode): { options: { code: SceneCode; label: string }[]; selected: SceneSelection } {
  return {
    options: ["hospital", "long_term_care", "factory", "office", "campus", "civil_defense"].map((code) => {
      const config = getSceneConfig(code as SceneCode);
      return { code: config.code, label: config.label };
    }),
    selected: selectScene(active),
  };
}
