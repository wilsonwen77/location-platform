#!/usr/bin/env node
/** One maintained entry for fast backend checks. */
import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const withDb = process.argv.includes("--with-db");
const python = process.env.LOCATION_PYTHON || "python";
const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1" };

const checks = [
  ["authorization", python, ["tests/unit/authorization/test_authorization.py"]],
  ["role management", python, ["tests/unit/authorization/test_role_management.py"]],
  ["resource scaffold", python, ["tests/tooling/test_scaffold_resource.py"]],
  ["building unit", python, ["tests/unit/facilities/test_buildings.py"]],
  ["building contract", process.execPath, ["--test", "tests/contract/buildings_contract.test.mjs"]],
  ["authorization catalog contract", process.execPath,
    ["--test", "tests/contract/authorization_catalog_contract.test.mjs"]],
  ["asset authorization contract", process.execPath,
    ["--test", "tests/contract/asset_authorization_contract.test.mjs"]],
];
if (withDb) {
  checks.push(["building HTTP + PostgreSQL", python,
    ["tests/integration/facilities/verify_buildings_http_db.py"]]);
  checks.push(["role management HTTP + PostgreSQL", python,
    ["tests/integration/authorization/verify_role_management_http_db.py"]]);
  checks.push(["asset authorization HTTP + PostgreSQL", python,
    ["tests/integration/assets/verify_assets_http.py"]]);
}

for (const [name, command, args] of checks) {
  console.log(`\n[fast-factory] ${name}`);
  const result = spawnSync(command, args, { cwd: root, env, stdio: "inherit" });
  if (result.error) {
    console.error(`[fast-factory] ${name} could not start: ${result.error.message}`);
    process.exit(2);
  }
  if (result.status !== 0) {
    console.error(`[fast-factory] ${name} failed with exit ${result.status ?? 1}`);
    process.exit(result.status ?? 1);
  }
}

console.log(`\nFAST_FACTORY_VERIFY=PASS checks=${checks.length} with_db=${withDb}`);
