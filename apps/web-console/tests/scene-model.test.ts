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
