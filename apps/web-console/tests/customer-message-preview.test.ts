import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const source = readFileSync(new URL("../src/previews/CareOverviewPreview.tsx", import.meta.url), "utf8");

test("最近活動第三欄提供 15 字顧客留言快覽並跳到留言清單", () => {
  assert.match(source, /顧客最新留言快覽/);
  assert.match(source, /slice\(0, 15\)/);
  assert.match(source, /customer-message-list/);
  assert.match(source, /openCustomerMessages/);
});
