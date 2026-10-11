// PLATFORM-T01 工具鏈判準測試（Codex 窄化複驗後重寫）。
//
// 設計變更：直接測 scripts/lib/toolchain-rules.mjs 的純邏輯，
// 不再透過 CLI 注入 fixture。舊版靠 --probe 注入，那個旗標本身就是假綠後門（C1），
// 而且依賴 mkdtempSync 建暫存目錄，在唯讀 CI 會偽失敗（Codex 複驗時實際踩到）。
//
// 硬規則③：測試必須包含「刪掉整個欄位 / 換掉整個入口」這一類，
// 不只是「改壞內容」。C1 的根因就是舊測試只測後者。
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { REQUIRED_TOOLS, CODES, requiredKind, satisfies, validateLock, evaluate }
  from "../../scripts/lib/toolchain-rules.mjs";

const ROOT = new URL("../../", import.meta.url).pathname.replace(/^[/]([A-Za-z]:)/, "$1");
const lock = () => JSON.parse(readFileSync(ROOT + "toolchain.lock.json", "utf8"));

// 由鎖檔的 required 造出「完全相符」的量測值，用來證明判準不是永遠紅燈。
function matching(l) {
  const m = {};
  for (const name of REQUIRED_TOOLS) {
    const req = l.tools[name].required;
    m[name] = req === "present" ? "present" : req.replace(/[.]x$/, ".0");
  }
  return m;
}

test("必要工具清單寫在程式碼裡，不是從鎖檔讀", () => {
  assert.ok(REQUIRED_TOOLS.length >= 8);
  assert.ok(Object.isFrozen(REQUIRED_TOOLS));
});

test("鎖檔結構合法", () => {
  assert.deepEqual(validateLock(lock()), []);
});

test("allow：量測值完全符合 required 時零錯誤", () => {
  const l = lock();
  const r = evaluate(l, matching(l));
  assert.deepEqual(r.lockErrors, []);
  assert.deepEqual(r.drifts, []);
  assert.deepEqual(r.missing, []);
});

test("deny：版本漂移被判為 drift", () => {
  const l = lock();
  const m = matching(l);
  m.node = "1.2.3";
  const r = evaluate(l, m);
  assert.equal(r.drifts.length, 1);
  assert.match(r.drifts[0], /node/);
});

test("dependency：工具缺失被判為 missing", () => {
  const l = lock();
  const m = matching(l);
  m.node = null;
  const r = evaluate(l, m);
  assert.equal(r.missing.length, 1);
});

// ---- 以下是「整個欄位 / 整個入口被換掉」這一類（硬規則③）----

test("mutation：tools 清成空物件必須紅燈，而且錯誤數等於必要工具數", () => {
  const errs = validateLock({ schemaVersion: "loc-toolchain-lock.v1", tools: {} });
  assert.equal(errs.length, REQUIRED_TOOLS.length);
});

test("mutation：tools 換成陣列必須紅燈", () => {
  const errs = validateLock({ schemaVersion: "loc-toolchain-lock.v1", tools: [] });
  assert.ok(errs.length > 0);
  assert.match(errs.join(" "), /tools 必須是物件/);
});

test("mutation：整個 tools 欄位刪掉必須紅燈", () => {
  const errs = validateLock({ schemaVersion: "loc-toolchain-lock.v1" });
  assert.ok(errs.length > 0);
});

test("mutation：拿掉任一個必要工具必須紅燈", () => {
  for (const name of REQUIRED_TOOLS) {
    const l = lock();
    delete l.tools[name];
    const errs = validateLock(l);
    assert.ok(errs.some((e) => e.includes(name)), name + " 被拿掉卻沒報錯");
  }
});

test("mutation：schemaVersion 被換掉必須紅燈", () => {
  const l = lock();
  l.schemaVersion = "something-else";
  assert.ok(validateLock(l).length > 0);
});

test("mutation：每個工具的 required 被改成放寬寫法都必須紅燈", () => {
  for (const bad of ["*", ">=24", "^24.17.0", "latest", "", "24.x", "24.17.0.1", "01.2", "1.02", null, 24]) {
    const l = lock();
    l.tools.node.required = bad;
    assert.ok(validateLock(l).length > 0, JSON.stringify(bad) + " 竟然被接受");
  }
});

test("mutation：observed 或 measuredAt 被刪掉必須紅燈", () => {
  for (const field of ["observed", "measuredAt"]) {
    const l = lock();
    delete l.tools.node[field];
    assert.ok(validateLock(l).some((e) => e.includes("node")), field + " 被刪卻沒報錯");
  }
});

test("x.y.x 只放行同一 minor", () => {
  assert.equal(satisfies("11.4.x", "11.4.9"), true);
  assert.equal(satisfies("11.4.x", "11.19.0"), false);
});

test("requiredKind 的完整判準表", () => {
  const table = {
    present: "present", "24.17.0": "exact", "18.6": "exact", "11.4.x": "minor",
    "24.x": "invalid", "24.17.0.1": "invalid", "01.2": "invalid", "1.02": "invalid",
    "00.00": "invalid", "999999999999999999.1.x": "invalid",
    "": "invalid", "*": "invalid", ">=24": "invalid", "^24.17.0": "invalid", latest: "invalid",
  };
  for (const [input, want] of Object.entries(table)) {
    assert.equal(requiredKind(input), want, JSON.stringify(input) + " 判成 " + requiredKind(input));
  }
});

test("實機故意違規：live 檢查在本機必須非零，且輸出 probeSource=live", () => {
  const r = spawnSync(process.execPath, [ROOT + "scripts/check-toolchain.mjs"],
    { encoding: "utf8", shell: false, timeout: 120000 });
  const out = String(r.stdout ?? "") + String(r.stderr ?? "");
  assert.notEqual(r.status, 0, "本機 Node/Python 與藍圖不同，live 檢查不可能是 0");
  assert.match(out, /probeSource=live/);
  assert.ok(out.includes(CODES.DRIFT) || out.includes(CODES.MISSING));
});

test("check-toolchain 不得提供任何可替換證據來源的旗標", () => {
  const src = readFileSync(ROOT + "scripts/check-toolchain.mjs", "utf8");
  const code = src.split("\n").filter((l) => !l.trimStart().startsWith("//")).join("\n");
  assert.ok(!code.includes("shell: true"), "不得使用 shell: true");
  assert.ok(!code.includes("arg(\"probe\""), "不得保留 --probe");
  assert.ok(!code.includes("arg(\"gate\""), "不得保留 --gate");
});

test("require-dependency 與 preflight 也不得有 shell:true 或繞過旗標", () => {
  for (const f of ["scripts/require-dependency.mjs", "scripts/preflight-review.mjs"]) {
    const src = readFileSync(ROOT + f, "utf8");
    const code = src.split("\n").filter((l) => !l.trimStart().startsWith("//")).join("\n");
    assert.ok(!code.includes("shell: true"), f + " 不得使用 shell: true");
    assert.ok(!code.includes("skip-gate"), f + " 不得保留 --skip-gate");
  }
});
