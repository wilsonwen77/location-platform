import test from "node:test";
import assert from "node:assert/strict";
import { sosQueueStatus } from "../src/features/sos/status.ts";
import { fusedQualityLabel } from "../src/features/location/labels.ts";
import { bleBindingLabel } from "../src/features/ble/status.ts";
test("手機狀態文字保持白話且不冒充實機", () => {
  assert.equal(sosQueueStatus(1, 0), "pending"); assert.equal(sosQueueStatus(1, 5), "blocked");
  assert.equal(fusedQualityLabel("good"), "定位良好"); assert.match(bleBindingLabel("AA:BB", "simulated"), /模擬/);
});
