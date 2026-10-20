// PLATFORM-T01 版型測試：藍圖 02 要求的模組化骨架存在，且沒有提前出現業務邏輯。
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { execFileSync } from "node:child_process";

const ROOT = new URL("../../", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
const at = (...p) => join(ROOT, ...p);

const APPS = ["web-console", "mobile-app", "api-host", "worker", "device-simulator"];
const MODULES = ["identity", "tenancy", "facilities", "assets", "devices", "ingestion",
  "positioning", "safety", "inventory", "handover", "audit", "integration"];
const PACKAGES = ["api-client-ts", "contracts", "design-tokens", "i18n", "test-fixtures"];
const ROOT_FILES = [".gitignore", ".gitattributes", ".node-version", ".python-version",
  "README.md", "package.json", "pnpm-workspace.yaml", "pyproject.toml", "toolchain.lock.json"];

test("根設定檔齊備", () => {
  for (const f of ROOT_FILES) assert.ok(existsSync(at(f)), `缺 ${f}`);
});

test("禁止 npm / yarn lockfile", () => {
  for (const f of ["package-lock.json", "yarn.lock", "npm-shrinkwrap.json"]) {
    assert.ok(!existsSync(at(f)), `不得出現 ${f}`);
  }
});

test("apps 五個 shell 各自是獨立小模組", () => {
  for (const a of APPS) {
    assert.ok(statSync(at("apps", a)).isDirectory(), `缺 apps/${a}`);
    assert.ok(existsSync(at("apps", a, "README.md")), `缺 apps/${a}/README.md`);
  }
});

test("modules 十二個模組都有藍圖 §4 要求的檔案邊界", () => {
  for (const m of MODULES) {
    for (const f of ["domain.py", "application.py", "ports.py", "api.py", "__init__.py"]) {
      assert.ok(existsSync(at("modules", m, f)), `缺 modules/${m}/${f}`);
    }
    assert.ok(statSync(at("modules", m, "adapters")).isDirectory(), `缺 modules/${m}/adapters`);
    assert.ok(statSync(at("modules", m, "tests")).isDirectory(), `缺 modules/${m}/tests`);
  }
});

test("packages 五個 workspace shell 存在", () => {
  for (const p of PACKAGES) assert.ok(statSync(at("packages", p)).isDirectory(), `缺 packages/${p}`);
});

test("infra/compose 與 docs/decisions 存在", () => {
  assert.ok(existsSync(at("infra", "compose", "test.yml")), "缺 infra/compose/test.yml");
  assert.ok(readdirSync(at("docs", "decisions")).some((f) => f.endsWith(".md")), "docs/decisions 需至少一筆決策");
});

test("藍圖 §5 的根命令名稱全部存在", () => {
  const pkg = JSON.parse(readFileSync(at("package.json"), "utf8"));
  for (const s of ["bootstrap", "lint", "typecheck", "test", "test:contract", "test:e2e", "app:android", "compose:test"]) {
    assert.ok(pkg.scripts?.[s], `package.json 缺 script ${s}`);
  }
  const py = readFileSync(at("pyproject.toml"), "utf8");
  assert.match(py, /\[tool\.pytest\.ini_options\]/, "pyproject 缺 pytest 設定（uv run pytest 入口）");
  assert.match(py, /alembic/, "pyproject 缺 alembic 依賴（uv run alembic 入口）");
});

test("空 shell 不得提前出現後續任務卡的業務邏輯", () => {
  const banned = /\b(CREATE TABLE|ROW LEVEL SECUR|jwt\.decode|haversine|trilater|fall_suspected|sos_event)/i;
  // PLATFORM-T02 R2：遞迴時跳過 `generated/` 子目錄（例如 apps/api-host/src/api_host/generated/
  // 由 platform/scripts/generate-contracts.py 從合約輸出，必然包含上游 OpenAPI 的欄位
  // 與列舉值名稱）。此為 Wilson 2026-10-12 R2 授權的狹義調整；黑名單本身與非 generated
  // 子目錄的覆蓋不得弱化。相關實證：platform/tests/contract/suite.test.mjs 的 "R2-A2:
  // layout.test.mjs 對非 generated 檔仍會攔截 banned token" 子測。
  const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const fp = join(dir, e.name);
    if (e.isDirectory()) {
      if (e.name === "node_modules" || e.name === "generated") return [];
      return walk(fp);
    }
    return /\.(py|ts|tsx|mjs|js|sql|yaml|yml)$/.test(e.name) ? [fp] : [];
  });
  for (const f of [...walk(at("modules")), ...walk(at("apps"))]) {
    assert.ok(!banned.test(readFileSync(f, "utf8")), `${f} 出現後續任務卡的業務邏輯`);
  }
});

test("每個 shell 檔都遠小於藍圖 500 行停損線", () => {
  const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const fp = join(dir, e.name);
    if (e.isDirectory()) return e.name === "node_modules" ? [] : walk(fp);
    return /\.(py|ts|tsx|mjs)$/.test(e.name) ? [fp] : [];
  });
  for (const f of [...walk(at("modules")), ...walk(at("apps"))]) {
    const n = readFileSync(f, "utf8").split("\n").length;
    assert.ok(n < 500, `${f} 有 ${n} 行，超過 500 行停損線`);
  }
});

test("platform 是獨立 Git repo 且沒有 remote", () => {
  const git = (...a) => execFileSync("git", ["-C", ROOT, ...a], { encoding: "utf8" }).trim();
  assert.equal(git("rev-parse", "--is-inside-work-tree"), "true");
  assert.equal(git("remote", "-v"), "", "本輪禁止設定 remote");
});
