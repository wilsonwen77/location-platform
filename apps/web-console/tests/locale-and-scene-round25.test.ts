import test from "node:test";
import assert from "node:assert/strict";
import { localeLabel, localeText, normalizeLocale, supportedLocales } from "../src/i18n/catalog.ts";
import { resolveScene3D } from "../src/scene3d/model.ts";
import { floorTransition } from "../src/scene3d/transition.ts";
import { validateScene3DAsset } from "../src/scene3d/asset-manifest.ts";
import { loadScene3DAsset } from "../src/scene3d/loader.ts";

test("五語系字典可切換且未知值回繁中", () => {
  assert.equal(supportedLocales.length, 5); assert.equal(normalizeLocale("xx"), "zh-TW");
  assert.equal(localeLabel("en"), "English"); assert.equal(localeText("ja", "languageChanged"), "言語を変更しました");
});
test("3D 狀態依品質決定開場動畫與樓層方向", () => {
  const state = resolveScene3D(true, "full", true, "high");
  assert.equal(state.startupAnimation, true); assert.equal(floorTransition(state, "1F", "2F").direction, "up");
  assert.equal(floorTransition(resolveScene3D(true, "full", true, "low"), "2F", "1F").direction, "down");
  assert.equal(floorTransition(state, "1F", "1F").durationMs, 0);
});
test("3D 資產路徑只允許同源安全路徑並限制大小", async () => {
  assert.throws(() => validateScene3DAsset({ assetId: "x", url: "//evil/x.glb", sha256: "a".repeat(64), bytes: 4 }), /SCENE3D_ASSET_INVALID/);
  await assert.rejects(() => loadScene3DAsset({ assetId: "x", url: "/x.glb", sha256: "a".repeat(64), bytes: 50 * 1024 * 1024 + 1 }, async () => new ArrayBuffer(1)), /SCENE3D_ASSET_TOO_LARGE/);
});
