import test from "node:test";
import assert from "node:assert/strict";
import { startInventory, rejectHandover } from "../src/operations/api.ts";
test("lifecycle helpers send version header and explicit action payload", async () => {
  const old = globalThis.fetch; let seen: Request | undefined;
  globalThis.fetch = async (input, init) => { seen = new Request(new URL(String(input), "https://local.test"), init); return new Response(JSON.stringify({ status: "running" }), { status: 200 }); };
  await startInventory("s1", 3, { siteId: "site", token: "t" }); assert.equal(seen!.headers.get("If-Match"), "3"); assert.match(seen!.url, /\/start/);
  await rejectHandover("h1", 4, { siteId: "site", token: "t" }); assert.equal(seen!.headers.get("If-Match"), "4"); assert.match(await seen!.text(), /現場覆核後拒絕/);
  globalThis.fetch = old;
});
