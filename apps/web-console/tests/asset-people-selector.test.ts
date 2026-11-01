import test from "node:test";
import assert from "node:assert/strict";
import { filterPeople } from "../src/operations/people.ts";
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
