import assert from "node:assert/strict";
import test from "node:test";

import { classifyCsvRows, inspectCsvKey, parseCsv, requireCsvColumns, serializeCsv } from "../src/shared/csv.ts";

test("CSV 可處理中文、逗號、換行與雙引號", () => {
  const csv = serializeCsv([{ name: "北區,一樓", note: "他說\"已到\"\n待確認" }], ["name", "note"]);
  assert.deepEqual(parseCsv(csv), [{ name: "北區,一樓", note: "他說\"已到\"\n待確認" }]);
});

test("CSV 可讀取 BOM、CRLF，並拒絕欄位數錯誤", () => {
  assert.deepEqual(parseCsv("\uFEFFid,name\r\n1,測試\r\n"), [{ id: "1", name: "測試" }]);
  assert.throws(() => parseCsv("id,name\n1\n"), /欄位數不符/);
});

test("CSV 拒絕重複或空白欄位名稱", () => {
  assert.throws(() => parseCsv("id,id\n1,2\n"), /不可重複/);
  assert.throws(() => parseCsv("id,\n1,2\n"), /不可空白/);
});

test("CSV 匯入可以先檢查必要欄位", () => {
  const rows = parseCsv("asset_id,estimated_at\na1,2026-11-01T12:00:00Z\n");
  requireCsvColumns(rows, ["asset_id", "estimated_at"]);
  assert.throws(() => requireCsvColumns(rows, ["asset_id", "latitude"]), /缺少必要欄位/);
});

test("CSV 預覽會找出空白與重複資產編號", () => {
  const rows = parseCsv("asset_id,estimated_at\na1,t1\n,t2\na1,t3\n");
  assert.deepEqual(inspectCsvKey(rows, "asset_id"), { missingRows: [3], duplicateValues: ["a1"] });
});

test("CSV 預覽會分類新增、更新與錯誤列", () => {
  const rows = parseCsv("asset_id,estimated_at\nnew-1,t1\nold-1,t2\nold-1,t3\n,t4\n");
  assert.deepEqual(classifyCsvRows(rows, "asset_id", new Set(["old-1"])), {
    createRows: [2], updateRows: [], invalidRows: [3, 4, 5],
  });
});
