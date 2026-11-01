import assert from "node:assert/strict";
import test from "node:test";

import { indoorFloorIds, indoorPositions, normalizeLatestPositions, parseIndoorFloorGeometry, positionCoordinateLabel, positionDisplayState, positionIsStale } from "../src/cop/model.ts";

test("室外座標且品質正常時顯示 live", () => {
  const [position] = normalizeLatestPositions({
    server_time: "2026-11-01T12:00:00Z",
    items: [{
      id: "p1", asset_id: "a1", estimated_at: "2026-11-01T11:59:59Z",
      source_type: "gnss", latitude: 25.03, longitude: 121.56,
      quality_score: 90, quality_band: "excellent", simulated: false,
    }],
  }).items;
  assert.equal(positionDisplayState(position, Date.parse("2026-11-01T12:00:00Z")), "live");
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

test("座標說明會依室外、室內、未知狀態顯示白話內容", () => {
  const [outdoor, indoor, unknown] = normalizeLatestPositions({
    items: [
      { id: "p5", asset_id: "a5", latitude: 25.034, longitude: 121.5645, quality_band: "good" },
      { id: "p6", asset_id: "a6", floor_id: "B1", local_x: 3.2, local_y: 8, quality_band: "good" },
      { id: "p7", asset_id: "a7", quality_band: "stale" },
    ],
  }).items;
  assert.equal(positionCoordinateLabel(outdoor), "25.03400, 121.56450");
  assert.equal(positionCoordinateLabel(indoor), "室內 X=3.20, Y=8.00（B1）");
  assert.equal(positionCoordinateLabel(unknown), "尚無可用座標");
});

test("時間超過 60 秒時和 stale 品質共用同一套過期判定", () => {
  const [old] = normalizeLatestPositions({
    items: [{ id: "p8", asset_id: "a8", estimated_at: "2020-01-01T00:00:00Z", latitude: 25, longitude: 121, quality_band: "good" }],
  }).items;
  const now = Date.parse("2026-11-01T12:00:00Z");
  assert.equal(positionIsStale(old, now), true);
  assert.equal(positionDisplayState(old, now), "stale");
});

test("室內點可依樓層整理，沒有樓層編號的點不會被硬塞進樓層", () => {
  const positions = normalizeLatestPositions({
    items: [
      { id: "p9", asset_id: "a9", floor_id: "2F", local_x: 1, local_y: 2 },
      { id: "p10", asset_id: "a10", floor_id: "B1", local_x: 3, local_y: 4 },
      { id: "p11", asset_id: "a11", local_x: 5, local_y: 6 },
      { id: "p12", asset_id: "a12", floor_id: "2F", local_x: 7, local_y: 8 },
    ]
  }).items;
  assert.deepEqual(indoorFloorIds(positions), ["2F", "B1"].sort((a, b) => a.localeCompare(b, "zh-Hant")));
  assert.deepEqual(indoorPositions(positions, "2F").map((p) => p.assetId), ["a9", "a12"]);
  assert.deepEqual(indoorPositions(positions, "3F"), []);
});

test("樓層幾何契約接受公尺座標與區域，拒絕超出邊界資料", () => {
  const geometry = parseIndoorFloorGeometry({
    floor_id: "2F", width_m: 30, height_m: 20,
    walls: [{ start: [0, 0], end: [30, 0] }],
    zones: [{ id: "lab", label: "實驗室", polygon: [[1, 1], [10, 1], [10, 8]] }],
  });
  assert.equal(geometry.floorId, "2F");
  assert.equal(geometry.zones[0].polygon.length, 3);
  assert.throws(() => parseIndoorFloorGeometry({
    floor_id: "2F", width_m: 30, height_m: 20, walls: [],
    zones: [{ id: "bad", label: "越界", polygon: [[0, 0], [31, 0], [0, 1]] }],
  }), /超出樓層邊界/);
});
