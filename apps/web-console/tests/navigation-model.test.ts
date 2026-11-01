import test from "node:test";
import assert from "node:assert/strict";
import { normalizeRoutePreview, routeSummary } from "../src/navigation/model.ts";

const valid = {
  status: "preview",
  method: "manhattan-preview",
  accuracy_claim: "非 turn-by-turn；需實際幾何驗證",
  segments: [{ floor_id: "2F", points: [[1, 2], [8, 2], [8, 9]] }],
  connector_ids: [],
};

test("導航前端契約會保留預覽警語與樓層路段", () => {
  const route = normalizeRoutePreview(valid);
  assert.equal(route.segments[0].floor_id, "2F");
  assert.match(routeSummary(route), /預覽路線：2F/);
  assert.match(routeSummary(route), /非 turn-by-turn/);
});

test("錯誤狀態、非數字座標與空路段一律拒絕", () => {
  for (const bad of [
    { ...valid, status: "ready" },
    { ...valid, segments: [{ floor_id: "2F", points: [["x", 2]] }] },
    { ...valid, segments: [{ floor_id: "2F", points: [] }] },
  ]) assert.throws(() => normalizeRoutePreview(bad), /NAVIGATION_ROUTE_CONTRACT_INVALID/);
});
