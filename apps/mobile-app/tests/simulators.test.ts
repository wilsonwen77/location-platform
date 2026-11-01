import test from "node:test";
import assert from "node:assert/strict";
import { readBoundLocation } from "../src/features/location/service.ts";
import { createSimulatedBle, createSimulatedLocation } from "../src/platform/simulators.ts";

test("模擬器可重現 GPS 與 BLE 綁定，但證據仍是 simulated", async () => {
  const result = await readBoundLocation(createSimulatedLocation(), createSimulatedBle(), " aa:bb ");
  assert.equal(result.mac, "AA:BB");
  assert.equal(result.evidence, "simulated");
});
