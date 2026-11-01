import test from "node:test";
import assert from "node:assert/strict";
import { filterPeople } from "../src/operations/people.ts";
test("人員選擇器依站點與關鍵字篩選", () => {
  const people = [{ id: "u1", display_name: "王小明", site_ids: ["s1"] }, { id: "u2", display_name: "李小華", site_ids: ["s2"] }];
  assert.deepEqual(filterPeople(people, "王", "s1").map((person) => person.id), ["u1"]);
  assert.deepEqual(filterPeople(people, "", "s2").map((person) => person.id), ["u2"]);
});
