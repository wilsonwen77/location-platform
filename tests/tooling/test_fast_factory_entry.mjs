import { test } from "node:test";
import { strict as assert } from "node:assert";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..", "..");

test("fast factory is wired into package scripts, contract runner and README", () => {
  const pkg = JSON.parse(readFileSync(resolve(root, "package.json"), "utf8"));
  const runner = readFileSync(resolve(root, "tests", "contract", "run.mjs"), "utf8");
  const verify = readFileSync(resolve(root, "scripts", "verify-fast-factory.mjs"), "utf8");
  const readme = readFileSync(resolve(root, "README.md"), "utf8");

  assert.equal(pkg.scripts["test:fast-factory"], "node scripts/verify-fast-factory.mjs");
  assert.equal(pkg.scripts["test:fast-factory:db"], "node scripts/verify-fast-factory.mjs --with-db");
  assert.equal(pkg.scripts["resource:scaffold"], "python scripts/scaffold-resource.py");
  assert.match(runner, /buildings_contract\.test\.mjs/);
  assert.match(verify, /test_authorization\.py/);
  assert.match(verify, /test_scaffold_resource\.py/);
  assert.match(verify, /test_buildings\.py/);
  assert.match(verify, /--with-db/);
  assert.match(readme, /高速模組工廠/);
  assert.doesNotMatch(pkg.description, /尚無業務功能/);
});
