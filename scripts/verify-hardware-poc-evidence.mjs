import { readFileSync } from "node:fs";

const file = process.argv[2];
if (!file) { console.error("POC_EVIDENCE_USAGE: node scripts/verify-hardware-poc-evidence.mjs <json>"); process.exit(2); }
let rows;
try { rows = JSON.parse(readFileSync(file, "utf8")); } catch { console.error("POC_EVIDENCE_INVALID_JSON"); process.exit(21); }
if (!Array.isArray(rows) || rows.length === 0) { console.error("POC_EVIDENCE_EMPTY"); process.exit(21); }
const sources = new Set(["ble", "gps", "wifi", "uwb", "gateway"]);
const required = ["test_id", "device_id", "source", "observed_at", "evidence", "location_or_value", "accuracy_or_unit", "operator", "environment"];
const errors = [];
for (const [index, row] of rows.entries()) {
  if (!row || typeof row !== "object" || Array.isArray(row)) { errors.push(`${index}:row`); continue; }
  for (const key of required) if (!(key in row) || row[key] === "") errors.push(`${index}:${key}`);
  if (!sources.has(row.source)) errors.push(`${index}:source`);
  if (row.evidence !== "hardwareVerified") errors.push(`${index}:evidence`);
  if (Number.isNaN(Date.parse(row.observed_at))) errors.push(`${index}:observed_at`);
}
if (errors.length) { console.error(`POC_EVIDENCE_DENY ${errors.join(",")}`); process.exit(21); }
console.log(`POC_EVIDENCE_PASS rows=${rows.length}`);
