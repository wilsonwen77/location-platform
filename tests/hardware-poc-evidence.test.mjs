import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";

const script = fileURLToPath(new URL("../scripts/verify-hardware-poc-evidence.mjs", import.meta.url));
const valid = [{ test_id: "BLE-001", device_id: "tag-1", source: "ble", observed_at: "2026-11-02T00:00:00Z", evidence: "hardwareVerified", location_or_value: "AA:BB", accuracy_or_unit: "mac", operator: "tester", environment: "factory", notes: "" }];
test("真機 PoC 證據接受完整 hardwareVerified 紀錄", () => {
  const dir = mkdtempSync(join(tmpdir(), "location-poc-")); const file = join(dir, "valid.json"); writeFileSync(file, JSON.stringify(valid));
  try { const output = execFileSync(process.execPath, [script, file], { encoding: "utf8" }); assert.match(output, /POC_EVIDENCE_PASS rows=1/); } finally { rmSync(dir, { recursive: true, force: true }); }
});
test("真機 PoC 證據拒絕 simulated", () => {
  const dir = mkdtempSync(join(tmpdir(), "location-poc-")); const file = join(dir, "bad.json"); writeFileSync(file, JSON.stringify([{ ...valid[0], evidence: "simulated" }]));
  try { assert.throws(() => execFileSync(process.execPath, [script, file], { encoding: "utf8", stdio: "pipe" })); } finally { rmSync(dir, { recursive: true, force: true }); }
});
