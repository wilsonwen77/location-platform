import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "..", "src");
const actualModelPath = resolve(src, "shell", "model.ts");
const dependencyPath = process.env.LOC_SESSION_DEPENDENCY_FIXTURE === "1"
  ? resolve(src, "shell", "missing-model.ts")
  : actualModelPath;

test("Session 殼的模組依賴完整", () => {
  assert.equal(existsSync(dependencyPath), true, `SESSION_SHELL_DEPENDENCY_MISSING: ${dependencyPath}`);
  assert.equal(existsSync(resolve(src, "shell", "api.ts")), true);
  assert.equal(existsSync(resolve(src, "shell", "SessionPanel.tsx")), true);
});

test("/v1/me 固定走同源並帶目前記憶體 Token", () => {
  let api = readFileSync(resolve(src, "shell", "api.ts"), "utf8");
  if (process.env.LOC_SESSION_MUTATION_FIXTURE === "1") {
    api = api.replace('fetch("/v1/me"', 'fetch("/v1/not-me"');
  }
  assert.match(api, /fetch\("\/v1\/me"/);
  assert.match(api, /Authorization: `Bearer \$\{this\.token\}`/);
  assert.doesNotMatch(api, /baseUrl|http:\/\/|https:\/\//);
});

test("App 先驗證目前使用者，再載入角色；登出清空敏感工作狀態", () => {
  const app = readFileSync(resolve(src, "App.tsx"), "utf8");
  const meAt = app.indexOf("await sessionApi.getCurrentUser()");
  const templatesAt = app.indexOf("await api.listTemplates");
  const statusAt = app.indexOf("<StatusMessage message={message} />");
  const protectedWorkspaceAt = app.indexOf("{currentUser ? <>");
  assert.ok(meAt >= 0 && templatesAt > meAt, "必須先驗證 /v1/me，再讀角色範本");
  assert.ok(statusAt >= 0 && protectedWorkspaceAt > statusAt, "登入失敗訊息不能被登入閘門一起隱藏");
  for (const reset of [
    'setToken("")', "setCurrentUser(null)", "setTemplates([])",
    "setSelected(null)", "setRevision(null)", "setImpact(null)",
    "setAssignmentResult(null)", "setWorkspaceTenantId(null)",
  ]) assert.match(app, new RegExp(reset.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  assert.match(app, /workspaceTenantId !== user\.tenant_id/);
  assert.match(app, /Token 已變更，請先重新驗證身分/);
  assert.doesNotMatch(app, /localStorage|sessionStorage|document\.cookie/);
});

test("CurrentUser 契約允許合法資料並拒絕殘缺或型別錯誤資料", async () => {
  const { normalizeCurrentUser, scopeSummary } = await import(pathToFileURL(actualModelPath).href);
  const user = normalizeCurrentUser({
    id: "10000000-0000-0000-0000-000000000001",
    tenant_id: "20000000-0000-0000-0000-000000000002",
    display_name: "王小明",
    roles: ["site_manager"],
    site_ids: ["30000000-0000-0000-0000-000000000003"],
  });
  assert.equal(user.display_name, "王小明");
  assert.equal(scopeSummary(user), "1 個站點");
  assert.equal(scopeSummary({ ...user, site_ids: [] }), "整個客戶範圍");
  assert.throws(() => normalizeCurrentUser({ display_name: "缺欄位" }), /CURRENT_USER_CONTRACT_INVALID/);
  assert.throws(() => normalizeCurrentUser({ ...user, roles: "admin" }), /CURRENT_USER_CONTRACT_INVALID/);
});
