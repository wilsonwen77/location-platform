import test from "node:test";
import assert from "node:assert/strict";
import { getSceneConfig } from "../src/scenes/model.ts";
import { visibleScenePanels } from "../src/scenes/panels.ts";
test("scene feature flags only expose civil-defense panel when enabled", () => {
    assert.ok(visibleScenePanels(getSceneConfig("civil_defense")).includes("civildef"));
    assert.ok(!visibleScenePanels(getSceneConfig("factory")).includes("civildef"));
});
