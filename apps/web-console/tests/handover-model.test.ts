import test from "node:test";
import assert from "node:assert/strict";
import { exportHandoverCsv, handoverOperationHeaders, handoverStatusLabel } from "../src/handover/model.ts";
test("handover operation contract exports handover rows and optimistic lock header", () => {
    const csv = exportHandoverCsv({ id: "h1", code: "H1", status: "rejected", row_version: 2, items: [{ asset_id: "a1", discrepancy_note: "需人工確認" }] });
    assert.ok(csv.includes("需人工確認")); assert.equal(handoverOperationHeaders(2)["If-Match"], "2"); assert.equal(handoverStatusLabel.rejected, "已拒絕");
});
