import test from "node:test";
import assert from "node:assert/strict";
import { floorTransition } from "../src/scene3d/transition.ts";
import { resolveScene3D } from "../src/scene3d/model.ts";

test("3D 預覽只在已啟用且資產就緒時採用動畫時間", () => {
  assert.equal(floorTransition(resolveScene3D(false, "full", true), "1F", "2F").durationMs, 0);
  assert.equal(floorTransition(resolveScene3D(true, "full", true), "1F", "2F").durationMs, 650);
});
