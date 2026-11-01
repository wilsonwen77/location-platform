import { getSceneConfig } from "./model.ts";
import { visibleScenePanels } from "./panels.ts";
import type { SceneCode } from "./model.ts";
export function ScenePanelsSummary({ code }: { code: SceneCode }) {
  const config = getSceneConfig(code);
  return <p aria-label="場景功能面板">目前開啟：{visibleScenePanels(config).join("、")}</p>;
}
