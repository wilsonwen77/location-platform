#!/usr/bin/env node
// PLATFORM-T02 契約測試入口。被 platform/package.json 的 test:contract 呼叫。
// 以 node --test 的 TAP 格式跑共用契約與已整合的 building 契約。
// 禁止改成永遠回 0 的假成功；每輪必須執行 allow/deny/dependency/mutation。
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const here = dirname(fileURLToPath(import.meta.url));
const platformRoot = resolve(here, "..", "..");
const suite = resolve(here, "suite.test.mjs");
const buildings = resolve(here, "buildings_contract.test.mjs");
const authorizationCatalog = resolve(here, "authorization_catalog_contract.test.mjs");
const assetAuthorization = resolve(here, "asset_authorization_contract.test.mjs");

const r = spawnSync(process.execPath, ["--test", "--test-reporter=tap", suite, buildings, authorizationCatalog, assetAuthorization], {
  stdio: "inherit",
  cwd: platformRoot,
});

process.exit(r.status ?? 1);
