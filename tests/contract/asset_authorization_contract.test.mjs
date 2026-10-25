import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = process.env.LOCATION_PLATFORM_ROOT || resolve(here, "..", "..");
const routePath = resolve(root, "apps/api-host/src/api_host/routes_resources.py");
const migrationPath = process.env.LOC_ASSET_RBAC_DEPENDENCY_FIXTURE === "1"
  ? resolve(root, "infra/migrations/9999_missing_authorization_catalog.sql")
  : resolve(root, "infra/migrations/0017_authorization_catalog.sql");

test("資產四個 API 明確宣告讀取或管理權限", () => {
  const source = readFileSync(routePath, "utf8");
  assert.equal((source.match(/capability_code="assets\.asset\.read"/g) || []).length, 2);
  assert.equal((source.match(/capability_code="assets\.asset\.manage"/g) || []).length, 2);
  assert.match(source, /values = assets_domain\.validate_create\(body\)/);
  assert.match(source, /current = assets_app\.get_asset\(repository, asset_id\)/);
});

test("權限目錄 migration 必須提供資產讀取與管理能力", () => {
  assert.equal(existsSync(migrationPath), true, `缺少依賴：${migrationPath}`);
  const source = readFileSync(migrationPath, "utf8");
  assert.match(source, /'assets\.asset\.read'/);
  assert.match(source, /'assets\.asset\.manage'/);
});
