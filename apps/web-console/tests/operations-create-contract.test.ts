import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
const source = readFileSync(new URL("../src/operations/OperationsWorkspace.tsx", import.meta.url), "utf8");
test("清點與交接建立表單具備必要欄位與 API 呼叫", () => {
  assert.match(source, /建立清點代碼/); assert.match(source, /createInventorySession/);
  assert.match(source, /建立交接代碼/); assert.match(source, /createHandover/);
  assert.match(source, /empty_scope_confirmed: assets\.length === 0/);
});
