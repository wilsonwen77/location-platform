import test from "node:test";
import assert from "node:assert/strict";
import { exportInventoryCsv, inventoryOperationHeaders, inventoryStatusLabel } from "../src/inventory/model.ts";
test("inventory operation contract exports escaped rows and version header", () => {
    const csv = exportInventoryCsv({ id: "s1", code: "C1", status: "review", row_version: 3, cutoff_at: "", items: [{ asset_id: "a1", result: "missing", note: "含,逗號" }] });
    assert.ok(csv.includes('"含,逗號"')); assert.equal(inventoryOperationHeaders(3)["If-Match"], "3"); assert.equal(inventoryStatusLabel.review, "待覆核");
});
