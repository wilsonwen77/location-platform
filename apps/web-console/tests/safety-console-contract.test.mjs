import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const src = resolve(here, "..", "src");
const actualModelPath = resolve(src, "safety", "model.ts");
const dependencyPath = process.env.LOC_SAFETY_UI_DEPENDENCY_FIXTURE === "1"
  ? resolve(src, "safety", "missing-model.ts")
  : actualModelPath;

test("Safety Web 小模組依賴完整", () => {
  assert.equal(existsSync(dependencyPath), true, `SAFETY_UI_DEPENDENCY_MISSING: ${dependencyPath}`);
  assert.equal(existsSync(resolve(src, "safety", "api.ts")), true);
  assert.equal(existsSync(resolve(src, "safety", "SafetyConsole.tsx")), true);
});

test("Safety API 固定走同源且只接目前存在的列表與詳情", () => {
  const api = readFileSync(resolve(src, "safety", "api.ts"), "utf8");
  assert.match(api, /`\/v1\/safety-events\$\{query\}`/);
  assert.match(api, /`\/v1\/safety-events\/\$\{encodeURIComponent\(eventId\)\}`/);
  assert.match(api, /Authorization: `Bearer \$\{this\.token\}`/);
  assert.doesNotMatch(api, /baseUrl|http:\/\/|https:\/\/|localStorage|sessionStorage/);
});

test("登入後可切換安全事件，換 Token 或租戶會重建工作區", () => {
  const app = readFileSync(resolve(src, "App.tsx"), "utf8");
  assert.match(app, /setWorkspaceModule\("safety"\)/);
  assert.match(app, /workspaceModule === "safety"/);
  assert.match(app, /key={`\$\{currentUser\.tenant_id\}:\$\{token\}`}/);
  assert.match(app, /<SafetyConsole/);
});

test("Safety 使用者不會因缺少角色管理權限而被擋在總控台外", () => {
  const app = readFileSync(resolve(src, "App.tsx"), "utf8");
  const identityAcceptedAt = app.indexOf("setCurrentUser(user)");
  const roleTemplatesAt = app.indexOf("await api.listTemplates()");
  assert.ok(identityAcceptedAt >= 0 && identityAcceptedAt < roleTemplatesAt,
    "驗證 /v1/me 後要先接受登入情境，角色模組 403 不得阻擋 Safety 模組");
  assert.match(app, /error instanceof ApiProblem && error\.status === 403/);
});

test("尚未存在的安全狀態操作不做假按鈕", () => {
  const consoleSource = readFileSync(resolve(src, "safety", "SafetyConsole.tsx"), "utf8");
  for (const route of [":acknowledge", ":start-response", ":confirm", ":resolve", ":cancel-intent"])
    assert.doesNotMatch(consoleSource, new RegExp(route.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  assert.match(consoleSource, /目前是唯讀監看/);
});

test("mutation：疑似跌倒必須保留非診斷文字", () => {
  let model = readFileSync(actualModelPath, "utf8");
  if (process.env.LOC_SAFETY_UI_MUTATION_FIXTURE === "1") {
    model = model.replace('fall_suspected: "疑似跌倒"', 'fall_suspected: "確診跌倒"');
  }
  assert.match(model, /fall_suspected: "疑似跌倒"/);
  assert.doesNotMatch(model, /fall_suspected: "確診跌倒"/);
});
