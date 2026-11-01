import test from "node:test";
import assert from "node:assert/strict";
import { getSceneConfig, listSceneConfigs } from "../src/scenes/model.ts";

test("六種場景共用同一份權限外的呈現設定", () => {
  const scenes = listSceneConfigs();
  assert.equal(scenes.length, 6);
  assert.ok(getSceneConfig("hospital").enabledPanels.includes("patients"));
  assert.ok(getSceneConfig("factory").enabledPanels.includes("handover"));
  assert.equal(getSceneConfig("civil_defense").featureFlags.civilDefense, true);
});

test("場景設定是複本，修改畫面設定不會污染中央預設", () => {
  const scene = getSceneConfig("office");
  scene.enabledPanels.push("test-only");
  assert.equal(getSceneConfig("office").enabledPanels.includes("test-only"), false);
});

test("每個場景都有白話用途、使用者、工作與安全重點", () => {
  for (const code of ["hospital", "long_term_care", "factory", "office", "campus", "civil_defense"] as const) {
    const scene = getSceneConfig(code);
    assert.ok(scene.description.length > 10);
    assert.ok(scene.primaryUsers.length >= 2);
    assert.ok(scene.workflows.length >= 3);
    assert.ok(scene.safetyFocus.length > 4);
  }
});
