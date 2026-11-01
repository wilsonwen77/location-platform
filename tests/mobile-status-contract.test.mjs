import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
test("總控台已掛上資產與人員選擇器", () => {
  const source = readFileSync(new URL("../apps/web-console/src/operations/OperationsWorkspace.tsx", import.meta.url), "utf8");
  assert.match(source, /<AssetPicker/); assert.match(source, /<PeoplePicker/);
});
