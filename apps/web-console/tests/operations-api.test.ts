import test from "node:test";
import assert from "node:assert/strict";
import { getHandover, getInventorySession } from "../src/operations/api.ts";
test("operation API uses same-origin and site scope", async () => {
  const original = globalThis.fetch;
  const seen: Request[] = [];
  globalThis.fetch = async (input, init) => { seen.push(new Request(new URL(String(input), "https://local.test"), init)); return new Response(JSON.stringify({ id: "x" }), { status: 200 }); };
  await getInventorySession("s/1", { siteId: "site 1", token: "t" });
  await getHandover("h1", { siteId: "site 1", token: "t" });
  globalThis.fetch = original;
  assert.match(seen[0]!.url, /inventory\/sessions\/s%2F1/); assert.match(seen[0]!.url, /site_id=site%201/);
  assert.equal(seen[1]!.headers.get("Authorization"), "Bearer t");
});
