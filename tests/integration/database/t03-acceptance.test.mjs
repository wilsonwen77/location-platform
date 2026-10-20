// PLATFORM-T03 R2 整合測試（task-linked）。
// 把即時資料庫驗收（scripts/verify-database.py）接進專案 test runner：
// 它會啟動固定 digest 容器、套用 migration、跑 allow/deny/23503/RLS/分區/mutation，退出 0 才算過。
// 另加靜態回歸：鎖檔與依賴關卡必須是 3.6.4，不得退回 3.6.3。
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..");

test("版本回歸：toolchain.lock 綁 PostgreSQL 18.6 / PostGIS 3.6.4（非 3.6.3）", () => {
  const lock = JSON.parse(readFileSync(join(ROOT, "toolchain.lock.json"), "utf8"));
  assert.equal(lock.tools.postgresql.required, "18.6");
  assert.equal(lock.tools.postgis.required, "3.6.4");
  assert.notEqual(lock.tools.postgis.required, "3.6.3");
});

test("版本回歸：require-dependency 接受 3.6.4、拒絕 3.6.3", () => {
  const src = readFileSync(join(ROOT, "scripts", "require-dependency.mjs"), "utf8");
  assert.ok(src.includes('!== "3.6.4"'), "database 關卡應以 3.6.4 為判準");
  assert.ok(!src.includes('!== "3.6.3"'), "不得再以 3.6.3 為判準");
});

test("migration 檔齊全且精確 0001-0006 依序", () => {
  const files = readdirSync(join(ROOT, "infra", "migrations")).filter((f) => /^0\d+_.*\.sql$/.test(f)).sort();
  const prefixes = files.map((f) => f.slice(0, 4));
  for (const p of ["0001", "0002", "0003", "0004", "0005", "0006"]) {
    assert.ok(prefixes.includes(p), `缺 migration ${p}；實際前綴 ${prefixes.join(",")}`);
  }
  // 本任務精確為 0001-0006，不得有 0007+（Codex R2 Minor：避免額外 migration 混入）
  assert.equal(files.length, 6, `本任務 migration 應精確 6 個，實際 ${files.length}：${prefixes.join(",")}`);
  assert.ok(!prefixes.some((p) => p > "0006"), `不得有 0006 之後的 migration：${prefixes.join(",")}`);
});

test("依賴關卡強制固定 digest 容器、無繞過路徑（Codex R1 Major 修補）", () => {
  const src = readFileSync(join(ROOT, "scripts", "require-dependency.mjs"), "utf8");
  assert.ok(src.includes("sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677"), "須綁完整 digest");
  assert.ok(src.includes("RepoDigests"), "須以 RepoDigests 驗證容器映像");
  assert.ok(src.includes("LOC_DB_CONTAINER"), "須經固定映像容器");
  assert.ok(src.includes("major !== 18 || minor !== 6"), "須精確比對 PostgreSQL 18.6（含 minor）");
});

test("append-only 強制：migration 具不可繞過 trigger（Codex R1 Major 修補）", () => {
  const m1 = readFileSync(join(ROOT, "infra", "migrations", "0001_extensions_roles.sql"), "utf8");
  assert.ok(m1.includes("app.forbid_mutation"), "0001 須定義 forbid_mutation trigger 函式");
  const m5 = readFileSync(join(ROOT, "infra", "migrations", "0005_safety.sql"), "utf8");
  assert.ok(m5.includes("sos_transmissions_append_only"), "sos_transmissions 須掛 append-only trigger");
  assert.ok(!/GRANT UPDATE ON[^;]*sos_transmissions/.test(m5), "sos_transmissions 不得再授予 UPDATE");
});

// 即時資料庫完整驗收（啟動容器需時間；需要 docker）。
test("即時資料庫驗收 verify-database.py 退出 0（含 23503 / RLS / 分區 / mutation）", () => {
  const r = spawnSync("python", [join(ROOT, "scripts", "verify-database.py")], {
    encoding: "utf8",
    timeout: 240000,
    env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" },
  });
  const out = (r.stdout || "") + (r.stderr || "");
  assert.equal(r.status, 0, "verify-database.py 非零退出；輸出尾段:\n" + out.slice(-1500));
  assert.match(out, /PASS\] PostGIS 3\.6\.4/);
  assert.match(out, /DENY 跨租戶複合 FK = 23503/);
  assert.match(out, /PASS\].*fail-closed/);
  // Codex R2 Minor：直接斷言關鍵安全性質的即時實證都在輸出內
  assert.match(out, /PASS\].*transaction-local/, "須有 transaction-local 清除實證");
  assert.match(out, /PASS\] append-only trigger/, "須有 append-only trigger 擋 UPDATE/DELETE 實證");
  assert.match(out, /==== 總結 24\/24 PASS ====/, "即時驗收須 24/24 全綠");
});
