import test from "node:test";
import assert from "node:assert/strict";
import { floorTransition, motionPreference } from "../src/scene3d/transition.ts";
import { resolveScene3D } from "../src/scene3d/model.ts";

test("減少動態時樓層切換立即完成", () => {
  const state = resolveScene3D(true, motionPreference(true), true);
  assert.equal(floorTransition(state, "1F", "2F").durationMs, 0);
  assert.equal(floorTransition(resolveScene3D(true, "full", true), "1F", "2F").durationMs, 650);
});
