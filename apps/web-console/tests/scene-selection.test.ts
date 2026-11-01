import test from "node:test";
import assert from "node:assert/strict";
import { canShowPanel, selectScene } from "../src/scenes/selection.ts";

test("場景切換只改變面板顯示設定", () => {
  const factory = selectScene("factory");
  assert.equal(factory.active, "factory");
  assert.equal(canShowPanel(factory, "handover"), true);
  assert.equal(canShowPanel(factory, "patients"), false);
});
