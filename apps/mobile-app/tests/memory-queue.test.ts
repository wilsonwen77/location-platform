import test from "node:test";
import assert from "node:assert/strict";
import { MemoryOfflineQueue } from "../src/platform/memory-queue.ts";

test("離線佇列可查看與清空，但不會假裝已送達伺服器", async () => {
  const queue = new MemoryOfflineQueue<{ id: string }>();
  await queue.enqueue({ id: "sos-1" });
  assert.deepEqual(await queue.pending(), [{ id: "sos-1" }]);
  assert.deepEqual(await queue.drain(), [{ id: "sos-1" }]);
  assert.deepEqual(await queue.pending(), []);
});
