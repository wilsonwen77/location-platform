import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const app = readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
test("總控台已掛上清點交接與場景入口", () => {
  assert.match(app, /OperationsWorkspace/); assert.match(app, /workspaceModule === "operations"/);
  assert.match(app, /ScenePanelsSummary/); assert.match(app, /Scene3DStatus/);
});
