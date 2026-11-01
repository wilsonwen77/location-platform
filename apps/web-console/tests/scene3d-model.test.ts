import test from "node:test";
import assert from "node:assert/strict";
import { resolveScene3D } from "../src/scene3d/model.ts";

test("3D 預設可關閉，無資產或減少動態時回到 2D", () => {
  assert.equal(resolveScene3D(false, "full", true).fallback, "2d");
  assert.equal(resolveScene3D(true, "reduced", true).fallback, "2d");
  assert.equal(resolveScene3D(true, "full", false).fallback, "2d");
  assert.equal(resolveScene3D(true, "full", true).fallback, "3d");
});
