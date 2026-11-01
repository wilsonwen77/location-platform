import test from "node:test";
import assert from "node:assert/strict";
import { sceneFromPath, sceneRoutes } from "../src/scenes/registry.ts";

test("場景路由可由網址還原且未知路徑拒絕", () => {
  assert.equal(sceneRoutes().length, 6);
  assert.equal(sceneFromPath("/scene/hospital"), "hospital");
  assert.equal(sceneFromPath("/scene/unknown"), null);
});
