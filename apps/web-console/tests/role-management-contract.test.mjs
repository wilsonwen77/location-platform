import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "..", "src");
const actualModelPath = resolve(src, "role-management", "model.ts");
const dependencyPath = process.env.LOC_ROLE_UI_DEPENDENCY_FIXTURE === "1"
  ? resolve(src, "role-management", "missing-model.ts")
  : actualModelPath;

test("角色管理頁的必要模組存在", () => {
  assert.equal(existsSync(dependencyPath), true, `缺少依賴：${dependencyPath}`);
  assert.equal(existsSync(resolve(src, "role-management", "api.ts")), true);
  assert.equal(existsSync(resolve(src, "App.tsx")), true);
});

test("六個後端工作流程都有正式 API 接線", () => {
  const api = readFileSync(resolve(src, "role-management", "api.ts"), "utf8");
  for (const route of [
    "/v1/admin/role-templates", "/v1/admin/tenant-roles",
    ":preview", ":approve", ":activate", "/v1/admin/role-assignments",
  ]) assert.match(api, new RegExp(route.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  assert.match(api, /Idempotency-Key/);
  assert.match(api, /If-Match/);
});

test("Token 不可持久化，提出者自批警告必須留在畫面", () => {
  const app = readFileSync(resolve(src, "App.tsx"), "utf8");
  assert.doesNotMatch(app, /localStorage|sessionStorage|document\.cookie/);
  assert.match(app, /Token 只留在這個頁面的記憶體/);
  assert.match(app, /提出者不能核准自己/);
  assert.match(app, /if \(!token\.trim\(\)\) throw new Error/);
  assert.match(app, /new RoleApi\("", token\)/);
  assert.doesNotMatch(app, /setApiBase|API 位址/);
});

test("管理員可以在六套範本已知能力中微調，後端仍是最後裁決者", () => {
  const app = readFileSync(resolve(src, "App.tsx"), "utf8");
  assert.match(app, /templates\.flatMap\(\(template\) => template\.capabilities\)/);
  assert.match(app, /groupCapabilities\(availableCapabilities\)/);
  assert.match(app, /前端只提出申請，後端才是最後權限判斷/);
});

test("mutation：草稿與待核准版本不能繞過啟用閘門", () => {
  let model = readFileSync(actualModelPath, "utf8");
  if (process.env.LOC_ROLE_UI_MUTATION_FIXTURE === "1") {
    model = model.replace(
      'return status === "APPROVED" || status === "IMPACT_PREVIEW";',
      "return true;",
    );
  }
  assert.match(model, /return status === "APPROVED" \|\| status === "IMPACT_PREVIEW";/);
});
