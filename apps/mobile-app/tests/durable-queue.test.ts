import test from "node:test";
import assert from "node:assert/strict";
import { DurableOfflineQueue } from "../src/platform/durable-queue.ts";

test("可替換儲存的離線佇列能保留資料", async () => {
  const store = new Map<string, { id: string }[]>();
  const queue = new DurableOfflineQueue({
    read: async (key) => [...(store.get(key) ?? [])],
    write: async (key, values) => { store.set(key, [...values]); },
  }, "events");
  await queue.enqueue({ id: "1" });
  assert.deepEqual(await queue.pending(), [{ id: "1" }]);
  assert.deepEqual(await queue.drain(), [{ id: "1" }]);
});
