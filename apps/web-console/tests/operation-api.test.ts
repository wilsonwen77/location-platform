import test from "node:test";
import assert from "node:assert/strict";
import { inventoryExportUrl, inventoryCancelRequest } from "../src/inventory/api.ts";
import { handoverExportUrl, handoverRejectRequest } from "../src/handover/api.ts";
test("operation API helpers keep same-origin paths and versions", () => {
  assert.equal(inventoryExportUrl("s/1", "site 1"), "/v1/inventory/sessions/s%2F1/export.csv?site_id=site%201");
  assert.equal(handoverExportUrl("h1", "site"), "/v1/handovers/h1/export.csv?site_id=site");
  assert.equal(inventoryCancelRequest(4).headers?.["If-Match"], "4");
  const reject = handoverRejectRequest(2, "設備異常", "2026-11-02T00:00:00Z");
  assert.equal(reject.headers?.["If-Match"], "2"); assert.match(String(reject.body), /設備異常/);
});
