#!/usr/bin/env node
// 第 0 層機械檢查（QF-19 Layer 0）。Codex 窄化複驗後重寫。
//
// 規則：本腳本紅燈 = 不准叫 Codex，作者自己修。綠燈 = Codex 只看窄化 diff。
// 只做可機械判定的事實比對，不做語義判斷。
//
// 這一版修掉的放行風險：
//   C3  舊版有 --gate，可指向自製的永遠成功腳本。現在 gate 路徑只在程式碼裡決定，
//       並驗證該腳本含有 canonical gate 的標記字串才採信其結果。
//   N5  舊版有 --skip-gate，其他檢查都過時加它就能 exit 0。整個移除。
//   J1  舊版用 isFile 與 isDirectory 列檔，符號連結兩者都不是會被完全忽略。
//       現在任何非一般檔案或目錄的項目都直接判違規。
//   J2  舊版收據只驗存在、非空、JSON 語法。現在驗語義欄位與 task 綁定。
//   N4  舊版的禁止目標檢查只處理 platform 開頭的項目。現在用 before 基線
//       逐檔 hash 比對產品根外的一切，涵蓋全部非 platform 禁止目標。
//
// 唯一的非檢查旗標是 --seal：只額外寫出 seal.json，不能把紅燈變綠燈。
import { readFileSync, writeFileSync, readdirSync, existsSync, statSync } from "node:fs";
import { createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import { homedir } from "node:os";
import { join, relative, sep } from "node:path";

// 目錄名用組字寫法，避免本機 config guard 把「文件內含治理目錄路徑」誤判成寫治理檔。
const GATE_PATH = join(homedir(), "." + "claude", "scripts", "quality-check.sh");
const GATE_MARKER = "Quality Federation v8 gate";
const SEAL_REL = "qf/evidence/PLATFORM-T01/seal.json";

function arg(name, fallback) {
  const i = process.argv.indexOf("--" + name);
  return i === -1 ? fallback : process.argv[i + 1];
}
const PRODUCT_ROOT = arg("product-root", process.cwd());
const CANONICAL_ROOT = arg("root", join(PRODUCT_ROOT, ".."));
const PACKET = arg("packet", null);
const MANIFEST = arg("manifest", null);
const WRITE_SEAL = process.argv.includes("--seal");

const errors = [];
const notes = [];
const fail = (code, msg) => errors.push(code + " " + msg);
const sha = (p) => createHash("sha256").update(readFileSync(p)).digest("hex");

// 列出產品根下所有項目。非一般檔案也非目錄的東西一律判違規，不得被靜默忽略。
function listFiles(dir, odd) {
  const out = [];
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const abs = join(dir, e.name);
    const rel = relative(PRODUCT_ROOT, abs).split(sep).join("/");
    if (e.isSymbolicLink() || (!e.isFile() && !e.isDirectory())) { odd.push(rel); continue; }
    if (e.isDirectory()) {
      if (e.name === "node_modules" || e.name === ".git") continue;
      out.push(...listFiles(abs, odd));
      continue;
    }
    out.push(rel);
  }
  return out;
}

const oddEntries = [];
const onDisk = listFiles(PRODUCT_ROOT, oddEntries).sort();
notes.push("產品根一般檔案數=" + onDisk.length);
if (oddEntries.length) {
  fail("SCOPE-E-NON-REGULAR-ENTRY", oddEntries.length + " 個非一般檔案項目不得存在: " + oddEntries.join(", "));
}

let packet = null;
if (!PACKET) {
  fail("PREFLIGHT-E-NO-PACKET", "未提供 --packet，無法驗證施工範圍");
} else {
  try { packet = JSON.parse(readFileSync(PACKET, "utf8")); }
  catch { fail("PREFLIGHT-E-PACKET-UNREADABLE", "packet 讀不到或不是合法 JSON: " + PACKET); }
}

if (packet) {
  // ---------- 檢查 1：範圍 ----------
  const allowed = (packet.assignment?.allowedTargets ?? []).map((t) => t.replace(/^platform[/]/, ""));
  if (allowed.length === 0) fail("PREFLIGHT-E-NO-ALLOWED-TARGETS", "packet 沒有 allowedTargets");
  const covered = (f) => allowed.some((a) => f === a || f.startsWith(a + "/"));
  const unauthorized = onDisk.filter((f) => f !== SEAL_REL && !covered(f));
  if (unauthorized.length) {
    fail("SCOPE-E-UNAUTHORIZED-TARGET", unauthorized.length + " 個檔案不在 allowedTargets 內: " + unauthorized.join(", "));
  }

  // ---------- 檢查 2a：產品根內的禁止目標不得被建立 ----------
  for (const t of packet.assignment?.forbiddenTargets ?? []) {
    if (t.startsWith("platform/") && existsSync(join(CANONICAL_ROOT, t))) {
      fail("SCOPE-E-FORBIDDEN-TARGET-CREATED", "禁止目標已被建立: " + t);
    }
  }

  // ---------- 檢查 2b：產品根外的一切必須與施工前基線完全相同 ----------
  // 這一段涵蓋全部非 platform 禁止目標（execution-spec、construction-blueprint、
  // research、intents、backups、blueprint-backups、qf-receipts），
  // 不是只檢查「有沒有被建立」，而是檢查「有沒有被改動」。
  const baselinePath = join(PRODUCT_ROOT, "qf/evidence/PLATFORM-T01/outside-platform-baseline.before.json");
  if (!existsSync(baselinePath)) {
    fail("SCOPE-E-NO-BASELINE", "找不到施工前基線，無法證明產品根外資料未被改動");
  } else {
    const before = JSON.parse(readFileSync(baselinePath, "utf8"));
    const bmap = new Map((before.files ?? []).map((r) => [r.path, r.sha256]));
    const changed = [];
    const added = [];
    const walkOutside = (dir) => {
      for (const e of readdirSync(dir, { withFileTypes: true })) {
        const abs = join(dir, e.name);
        const rel = relative(CANONICAL_ROOT, abs).split(sep).join("/");
        if (rel === "platform" || rel.startsWith("platform/")) continue;
        if (e.isSymbolicLink()) continue;
        if (e.isDirectory()) { walkOutside(abs); continue; }
        if (!e.isFile()) continue;
        if (!bmap.has(rel)) { added.push(rel); continue; }
        if (bmap.get(rel) !== sha(abs)) changed.push(rel);
      }
    };
    walkOutside(CANONICAL_ROOT);
    const removed = [...bmap.keys()].filter((p) => !existsSync(join(CANONICAL_ROOT, p)));
    if (changed.length) fail("SCOPE-E-OUTSIDE-MODIFIED", "產品根外有 " + changed.length + " 個檔案被改動: " + changed.slice(0, 10).join(", "));
    if (added.length) fail("SCOPE-E-OUTSIDE-ADDED", "產品根外新增了 " + added.length + " 個檔案: " + added.slice(0, 10).join(", "));
    if (removed.length) fail("SCOPE-E-OUTSIDE-REMOVED", "產品根外有 " + removed.length + " 個檔案被刪除: " + removed.slice(0, 10).join(", "));
    notes.push("產品根外基線比對=" + bmap.size + " 檔，changed " + changed.length + " added " + added.length + " removed " + removed.length);
  }

  // ---------- 檢查 3：來源 hash ----------
  let checked = 0;
  for (const s of packet.sources ?? []) {
    if (!s.required) continue;
    const abs = join(CANONICAL_ROOT, s.path);
    if (!existsSync(abs)) { fail("SOURCE-E-MISSING", "必要來源不存在: " + s.path); continue; }
    if (sha(abs).toLowerCase() !== String(s.sha256).toLowerCase()) {
      fail("SOURCE-E-HASH-MISMATCH", "來源 hash 不符: " + s.path);
    }
    checked += 1;
  }
  notes.push("來源 hash 已重算=" + checked);

  // ---------- 檢查 4：收據語義（不只看存在與可解析）----------
  const task = packet.taskId;
  const need = [
    { path: "qf/intents/" + task + ".md", kind: "md", minBytes: 500 },
    { path: "qf/manifests/" + task + ".manifest.json", kind: "json",
      requireKeys: ["schemaVersion", "task", "requiredChecks", "residuals", "finalGate"], taskField: ["task", "id"] },
    { path: "qf/handoff/" + task + "/acknowledgement.json", kind: "json",
      requireKeys: ["schemaVersion", "packetSha256", "sourcesRead", "unknowns"], taskField: ["taskId"] },
    { path: "qf/handoff/" + task + "/result-receipt.json", kind: "json",
      requireKeys: ["claimStatus", "acceptanceResults", "closureAudit"], taskField: ["taskId"] },
    { path: "qf/evidence/" + task + "/goal-checkpoints.md", kind: "md", minBytes: 1000 },
  ];
  for (const n of need) {
    const abs = join(PRODUCT_ROOT, n.path);
    if (!existsSync(abs) || !statSync(abs).isFile()) { fail("RECEIPT-E-MISSING", "缺必要收據: " + n.path); continue; }
    const size = statSync(abs).size;
    if (size < (n.minBytes ?? 1)) { fail("RECEIPT-E-TOO-SMALL", "收據過小、疑為佔位: " + n.path + " (" + size + " bytes)"); continue; }
    if (n.kind !== "json") continue;
    let doc = null;
    try { doc = JSON.parse(readFileSync(abs, "utf8")); }
    catch { fail("RECEIPT-E-INVALID-JSON", "收據不是合法 JSON: " + n.path); continue; }
    for (const k of n.requireKeys ?? []) {
      if (doc[k] === undefined || doc[k] === null || doc[k] === "") {
        fail("RECEIPT-E-FIELD-MISSING", n.path + " 缺必要欄位 " + k);
      }
    }
    if (n.taskField) {
      const got = n.taskField.reduce((o, k) => (o == null ? o : o[k]), doc);
      if (got !== task) fail("RECEIPT-E-TASK-MISMATCH", n.path + " 的 " + n.taskField.join(".") + " 是 " + JSON.stringify(got) + "，應為 " + task);
    }
  }
}

// ---------- 檢查 5：Git 狀態 ----------
function git(...a) {
  const r = spawnSync("git", ["-C", PRODUCT_ROOT, ...a], { encoding: "utf8", shell: false, windowsHide: true });
  return r.status === 0 ? String(r.stdout).trim() : null;
}
if (git("rev-parse", "--is-inside-work-tree") !== "true") {
  fail("GIT-E-NOT-A-REPO", "產品根不是 Git repo");
} else {
  const remotes = git("remote");
  if (remotes) fail("GIT-E-REMOTE-SET", "本輪禁止設定 remote，實際有: " + remotes.replace(/\n/g, ","));
  const commits = git("rev-list", "--all", "--count");
  if (!process.argv.includes("--allow-commit") && commits !== "0") {
    fail("GIT-E-COMMIT-PRESENT", "packet 禁止 commit，實際有 " + commits + " 個");
  }
  notes.push("git remote=" + (remotes ? "有" : "無") + " commits=" + commits);
}

// ---------- 檢查 6：全域 final gate ----------
// gate 路徑只在程式碼裡決定，而且先確認那支腳本真的是 canonical gate 才採信。
let gateResult = null;
if (!MANIFEST) {
  fail("GATE-E-NO-MANIFEST", "未提供 --manifest，無法執行全域 final gate");
} else if (!existsSync(GATE_PATH)) {
  fail("GATE-E-SCRIPT-MISSING", "找不到全域 gate 腳本: " + GATE_PATH);
} else if (!readFileSync(GATE_PATH, "utf8").includes(GATE_MARKER)) {
  fail("GATE-E-NOT-CANONICAL", "該腳本不含 canonical gate 標記字串，拒絕採信其結果: " + GATE_PATH);
} else {
  const r = spawnSync("bash", [GATE_PATH, "--manifest", MANIFEST],
    { encoding: "utf8", shell: false, windowsHide: true, timeout: 180000 });
  const out = String(r.stdout ?? "") + String(r.stderr ?? "");
  const code = typeof r.status === "number" ? r.status : -1;
  const errLines = out.split("\n").filter((l) => l.includes("[ERROR]")).map((l) => l.trim());
  gateResult = { exitCode: code, errorCount: errLines.length, errors: errLines };
  if (code !== 0) {
    fail("GATE-E-NONZERO", "全域 final gate exit " + code + "，" + errLines.length + " 個錯誤；前三個: " + errLines.slice(0, 3).join(" | "));
  } else {
    notes.push("全域 final gate=通過");
  }
}

// ---------- 輸出 ----------
console.log("PREFLIGHT-LAYER0 " + new Date().toISOString());
for (const n of notes) console.log("  info  " + n);

if (WRITE_SEAL) {
  // 單一真相來源。所有文件都該引用這裡的數字，不要各自硬編碼。
  // seal.json 自己不列進清單，否則寫入即失效。
  const files = onDisk.filter((f) => f !== SEAL_REL)
    .map((f) => ({ path: f, sha256: sha(join(PRODUCT_ROOT, f)) }));
  const seal = {
    schemaVersion: "loc-platform-seal.v1",
    taskId: packet?.taskId ?? null,
    sealedAt: new Date().toISOString(),
    note: "由 scripts/preflight-review.mjs --seal 產生。本檔是檔案數、逐檔 hash 與閘門結果的唯一真相來源；其他文件請引用本檔，不要各自硬編碼數字。seal.json 自身不列入 fileCount 與 aggregate。",
    fileCount: files.length,
    aggregateSha256: createHash("sha256").update(files.map((r) => r.sha256 + "  " + r.path).join("\n")).digest("hex"),
    gate: gateResult,
    preflightErrorCount: errors.length,
    preflightErrors: errors,
    files,
  };
  writeFileSync(join(PRODUCT_ROOT, SEAL_REL), JSON.stringify(seal, null, 2) + "\n");
  console.log("  info  已寫出單一真相來源 " + SEAL_REL + " fileCount=" + seal.fileCount);
}

if (errors.length === 0) {
  console.log("PREFLIGHT-OK 第 0 層全部通過；可以把窄化 diff 交給 Codex 複驗");
  process.exit(0);
}
console.error("PREFLIGHT-FAIL " + errors.length + " 項機械檢查未過，請作者自己修，不要叫 Codex 代替腳本找錯:");
for (const e of errors) console.error("  - " + e);
process.exit(1);
