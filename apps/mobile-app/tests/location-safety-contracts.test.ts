import test from "node:test";
import assert from "node:assert/strict";
import { bindBleMac } from "../src/features/ble/binding.ts";
import { fuseQuality } from "../src/features/location/fusion.ts";
import { sosRetryDecision } from "../src/features/sos/policy.ts";
import { deviceStateLabel } from "../src/features/device/state.ts";
test("mobile safety contracts validate BLE, fusion, SOS and device state", async () => {
  const result = await bindBleMac({ bindMac: async (mac) => ({ mac, evidence: "simulated" as const }) }, "aa-bb-cc-dd-ee-ff");
  assert.equal(result.mac, "AA:BB:CC:DD:EE:FF"); assert.equal(fuseQuality([{ source: "gps", accuracyM: 5, ageSec: 1 }]), "good");
  assert.equal(sosRetryDecision(5, false), "dead_letter"); assert.equal(deviceStateLabel("sleeping"), "休眠");
});
