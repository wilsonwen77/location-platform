import fs from "node:fs";
import path from "node:path";

const root = process.cwd();
const required = [
  "apps/api-host/src/api_host/main.py",
  "apps/web-console/src/inventory/api.ts",
  "apps/web-console/src/handover/api.ts",
  "modules/integration/csv_export.py",
  "infra/compose/test.yml",
];
const missing = required.filter((file) => !fs.existsSync(path.join(root, file)));
const result = { ready: missing.length === 0, missing, checkedAt: new Date().toISOString() };
console.log(`PLATFORM_READINESS=${JSON.stringify(result)}`);
process.exitCode = missing.length === 0 ? 0 : 21;
