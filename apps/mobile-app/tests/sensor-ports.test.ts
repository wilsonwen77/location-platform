import test from "node:test";
import assert from "node:assert/strict";
import { requireHardwareEvidence, type SignalReading } from "../src/platform/sensors.ts";

test("Wi-Fi/UWB 介面不把 simulated 當成實體證據", () => {
  const readings: SignalReading[] = [
    { source: "wifi", value: -50, unit: "dBm", observedAt: "2026-11-02T00:00:00Z", evidence: "simulated" },
    { source: "uwb", value: 4.2, unit: "m", observedAt: "2026-11-02T00:00:00Z", evidence: "hardwareVerified" },
  ];
  assert.deepEqual(requireHardwareEvidence(readings).map((item) => item.source), ["uwb"]);
});
