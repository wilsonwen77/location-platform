import test from "node:test";
import assert from "node:assert/strict";
import { readBoundLocation } from "../src/features/location/service.ts";
import { queueSos } from "../src/features/sos/queue.ts";

test("權限拒絕不會讀取定位", async () => {
  await assert.rejects(() => readBoundLocation(
    { permission: async () => "denied", read: async () => ({ latitude: 1, longitude: 2, accuracyM: 3, evidence: "simulated" }) },
    { bindMac: async (mac) => ({ mac, evidence: "simulated" }) }, null,
  ), /LOCATION_PERMISSION_DENIED/);
});

test("模擬資料保留 simulated，不冒充實機證據", async () => {
  const result = await readBoundLocation(
    { permission: async () => "granted", read: async () => ({ latitude: 1, longitude: 2, accuracyM: 3, evidence: "simulated" }) },
    { bindMac: async (mac) => ({ mac, evidence: "hardwareVerified" }) }, "AA:BB",
  );
  assert.equal(result.evidence, "simulated");
});

test("SOS 離線事件會進入佇列並帶證據等級", async () => {
  const rows: unknown[] = [];
  const event = await queueSos({ enqueue: async (value) => { rows.push(value); }, pending: async () => [] }, "app_button", "simulated", "2026-11-01T00:00:00Z");
  assert.equal(event.eventType, "sos");
  assert.equal(event.evidence, "simulated");
  assert.equal(rows.length, 1);
});
