import test from "node:test";
import assert from "node:assert/strict";
import { validateScene3DAsset } from "../src/scene3d/asset-manifest.ts";

test("3D 資產必須有本機路徑、sha256 與大小", () => {
  const asset = validateScene3DAsset({ assetId: "campus", url: "/models/campus.glb", sha256: "a".repeat(64), bytes: 1024 });
  assert.equal(asset.assetId, "campus");
  assert.throws(() => validateScene3DAsset({ assetId: "x", url: "https://example", sha256: "bad", bytes: 0 }), /SCENE3D_ASSET_INVALID/);
});
