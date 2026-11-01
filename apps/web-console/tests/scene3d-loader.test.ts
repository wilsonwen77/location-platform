import test from "node:test";
import assert from "node:assert/strict";
import { loadScene3DAsset } from "../src/scene3d/loader.ts";

test("3D 載入器先驗證 manifest 大小，不宣稱已驗 sha256", async () => {
  const result = await loadScene3DAsset({ assetId: "x", url: "/x.glb", sha256: "a".repeat(64), bytes: 4 }, async () => new ArrayBuffer(4));
  assert.equal(result.verified, "manifest-only");
  await assert.rejects(() => loadScene3DAsset({ assetId: "x", url: "/x.glb", sha256: "a".repeat(64), bytes: 4 }, async () => new ArrayBuffer(3)), /SCENE3D_ASSET_SIZE_MISMATCH/);
});
