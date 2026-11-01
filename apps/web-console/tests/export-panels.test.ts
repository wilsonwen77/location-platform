import test from "node:test";
import assert from "node:assert/strict";
import { inventoryExportUrl } from "../src/inventory/api.ts";
import { handoverExportUrl } from "../src/handover/api.ts";
import { visibleScenePanels } from "../src/scenes/panels.ts";
import { getSceneConfig } from "../src/scenes/model.ts";
test("export panels use stable same-origin endpoints", () => {
  assert.match(inventoryExportUrl("i1", "s1"), /inventory\/sessions\/i1\/export\.csv/);
  assert.match(handoverExportUrl("h1", "s1"), /handovers\/h1\/export\.csv/);
  assert.ok(visibleScenePanels(getSceneConfig("hospital")).includes("safety"));
});
