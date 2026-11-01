import test from "node:test";
import assert from "node:assert/strict";
import { getSceneConfig } from "../src/scenes/model.ts";
import { visibleScenePanels } from "../src/scenes/panels.ts";
test("scene feature flags only expose civil-defense panel when enabled", () => {
    assert.ok(visibleScenePanels(getSceneConfig("civil_defense")).includes("civildef"));
    assert.ok(!visibleScenePanels(getSceneConfig("factory")).includes("civildef"));
});
test("園區模式會顯示設定中宣告的資產、交接、清點與安全功能", () => {
    const panels = visibleScenePanels(getSceneConfig("campus"));
    assert.deepEqual(panels, ["map", "navigation", "assets", "handover", "safety", "inventory"]);
});
test("醫院與長照保留各自的專用面板", () => {
    assert.ok(visibleScenePanels(getSceneConfig("hospital")).includes("patients"));
    assert.ok(visibleScenePanels(getSceneConfig("long_term_care")).includes("residents"));
    assert.ok(visibleScenePanels(getSceneConfig("long_term_care")).includes("family"));
});
