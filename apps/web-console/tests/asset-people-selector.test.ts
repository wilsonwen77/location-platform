import test from "node:test";
import assert from "node:assert/strict";
import { filterPeople } from "../src/operations/people.ts";
import { listPeople } from "../src/operations/api.ts";
import { readFileSync } from "node:fs";
test("人員選擇器依站點與關鍵字篩選", () => {
  const people = [{ id: "u1", display_name: "王小明", site_ids: ["s1"] }, { id: "u2", display_name: "李小華", site_ids: ["s2"] }];
  assert.deepEqual(filterPeople(people, "王", "s1").map((person) => person.id), ["u1"]);
  assert.deepEqual(filterPeople(people, "", "s2").map((person) => person.id), ["u2"]);
});
test("選擇器元件存在並使用站點篩選", () => {
  const source = readFileSync(new URL("../src/operations/PeoplePicker.tsx", import.meta.url), "utf8");
  assert.match(source, /filterPeople/); assert.match(source, /選擇接收人/);
});

test("人員查詢固定使用 person 類型與目前站點", async () => {
  const original = globalThis.fetch;
  let seen = "";
  globalThis.fetch = (async (input) => { seen = String(input); return new Response(JSON.stringify({ items: [] }), { status: 200, headers: { "content-type": "application/json" } }); }) as typeof fetch;
  try { await listPeople({ token: "t", siteId: "site-1" }, "王"); }
  finally { globalThis.fetch = original; }
  assert.match(seen, /asset_type=person/); assert.match(seen, /site_id=site-1/); assert.match(seen, /q=%E7%8E%8B/);
});
