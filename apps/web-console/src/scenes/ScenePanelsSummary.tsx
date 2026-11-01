import { getSceneConfig } from "./model.ts";
import { visibleScenePanels } from "./panels.ts";
import type { SceneCode } from "./model.ts";
export function ScenePanelsSummary({ code }: { code: SceneCode }) {
  const config = getSceneConfig(code);
  return <section aria-label="場景功能說明"><p>{config.description}</p><p><strong>主要使用者：</strong>{config.primaryUsers.join("、")}</p><p><strong>主要工作：</strong>{config.workflows.join("、")}</p><p><strong>安全重點：</strong>{config.safetyFocus}</p><p aria-label="場景功能面板">目前開啟：{visibleScenePanels(config).join("、")}</p></section>;
}
