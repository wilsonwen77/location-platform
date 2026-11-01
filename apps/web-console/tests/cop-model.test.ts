import assert from "node:assert/strict";
import test from "node:test";

import { normalizeLatestPositions, positionDisplayState } from "../src/cop/model.ts";

test("室外座標且品質正常時顯示 live", () => {
  const [position] = normalizeLatestPositions({
    server_time: "2026-11-01T12:00:00Z",
    items: [{
      id: "p1", asset_id: "a1", estimated_at: "2026-11-01T11:59:59Z",
      source_type: "gnss", latitude: 25.03, longitude: 121.56,
      quality_score: 90, quality_band: "excellent", simulated: false,
    }],
  }).items;
  assert.equal(positionDisplayState(position), "live");
});

test("只有室內 local 座標時顯示 indoor，不假裝成戶外座標", () => {
  const [position] = normalizeLatestPositions({
    items: [{
      id: "p2", asset_id: "a2", estimated_at: "2026-11-01T12:00:00Z",
      source_type: "uwb", floor_id: "f1", local_x: 4, local_y: 8,
      quality_score: 80, quality_band: "good", simulated: false,
    }],
  }).items;
  assert.equal(positionDisplayState(position), "indoor");
});

test("沒有座標或資料過期時顯示 unknown 或 stale", () => {
  const [unknown] = normalizeLatestPositions({ items: [{ id: "p3", asset_id: "a3" }] }).items;
  assert.equal(positionDisplayState(unknown), "unknown");

  const [stale] = normalizeLatestPositions({
    items: [{
      id: "p4", asset_id: "a4", latitude: 25, longitude: 121,
      quality_score: 0, quality_band: "stale", simulated: false,
    }],
  }).items;
  assert.equal(positionDisplayState(stale), "stale");
});
