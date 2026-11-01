import type { SceneCode } from "./model";
import { sceneSwitcherView } from "./selection";
export { sceneSwitcherView } from "./selection";

export function SceneSwitcher({ active, onChange }: { active: SceneCode; onChange: (next: SceneCode) => void }) {
  const view = sceneSwitcherView(active);
  return <nav aria-label="場景切換">{view.options.map((option) => (
    <button key={option.code} type="button" aria-current={option.code === active ? "page" : undefined}
      onClick={() => onChange(option.code)}>{option.label}</button>
  ))}</nav>;
}
