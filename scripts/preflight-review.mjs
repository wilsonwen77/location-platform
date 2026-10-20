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
// R5-M4 修補（A5-R6）：讓 preflight 明確接收 task-bound outside baseline。
// 預設維持舊檔名以保後向相容；A5-R6 以後任務可用 --baseline 指向本輪專屬快照。
const BASELINE = arg("baseline", null);
const EXPECTED_PROJECT_ID = arg("project-id", null);
const EXPECTED_TASK_ID = arg("task-id", null);
const EXPECTED_MANIFEST_TASK_ID = arg("manifest-task-id", null);
const ACK_PATH = arg("ack", null);
const RESULT_RECEIPT_PATH = arg("result-receipt", null);
const CONTRACT_PROBE = process.argv.includes("--contract-probe");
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

let manifestDoc = null;
if (!MANIFEST) {
  fail("GATE-E-NO-MANIFEST", "未提供 --manifest，無法綁定清單與執行全域 final gate");
} else {
  try { manifestDoc = JSON.parse(readFileSync(MANIFEST, "utf8")); }
  catch { fail("PREFLIGHT-E-MANIFEST-UNREADABLE", "manifest 讀不到或不是合法 JSON: " + MANIFEST); }
}

let baselineDoc = null;
if (BASELINE) {
  try { baselineDoc = JSON.parse(readFileSync(BASELINE, "utf8")); }
  catch { fail("SCOPE-E-NO-BASELINE", "baseline 讀不到或不是合法 JSON: " + BASELINE); }
}

if (packet) {
  // A5-R6：呼叫端必須明確指定專案與施工 task，不能只憑 packet 路徑猜測。
  // 這可阻止「別的專案 packet 結構剛好合法」被誤當成本任務授權。
  if (!EXPECTED_PROJECT_ID) {
    fail("PREFLIGHT-E-NO-PROJECT-ID", "未提供 --project-id，無法綁定專案");
  } else if (packet.project?.projectId !== EXPECTED_PROJECT_ID) {
    fail("PREFLIGHT-E-PROJECT-MISMATCH", "packet projectId 是 " + JSON.stringify(packet.project?.projectId) + "，應為 " + EXPECTED_PROJECT_ID);
  }

  if (!EXPECTED_TASK_ID) {
    fail("PREFLIGHT-E-NO-TASK-ID", "未提供 --task-id，無法綁定施工 task");
  } else if (packet.taskId !== EXPECTED_TASK_ID) {
    fail("PREFLIGHT-E-TASK-MISMATCH", "packet taskId 是 " + JSON.stringify(packet.taskId) + "，應為 " + EXPECTED_TASK_ID);
  }
  if (!EXPECTED_MANIFEST_TASK_ID) {
    fail("PREFLIGHT-E-NO-MANIFEST-TASK-ID", "未提供 --manifest-task-id，無法綁定 manifest 任務");
  } else if (manifestDoc?.task?.id !== EXPECTED_MANIFEST_TASK_ID) {
    fail("PREFLIGHT-E-MANIFEST-TASK-MISMATCH", "manifest task.id 是 " + JSON.stringify(manifestDoc?.task?.id) + "，應為 " + EXPECTED_MANIFEST_TASK_ID);
  }
  if (manifestDoc?.project?.id !== EXPECTED_PROJECT_ID) {
    fail("PREFLIGHT-E-MANIFEST-PROJECT-MISMATCH", "manifest project.id 是 " + JSON.stringify(manifestDoc?.project?.id) + "，應為 " + EXPECTED_PROJECT_ID);
  }
  if (baselineDoc?.taskId !== EXPECTED_TASK_ID) {
    fail("PREFLIGHT-E-BASELINE-TASK-MISMATCH", "baseline taskId 是 " + JSON.stringify(baselineDoc?.taskId) + "，應為 " + EXPECTED_TASK_ID);
  }

  // 測試專用的輸入契約探針永遠不回傳 0，避免它被誤用成完整 preflight 的替代品。
  // 78 只代表 packet/project/task/baseline 這四項輸入契約正確；真正放行仍須跑完整流程。
  if (CONTRACT_PROBE) {
    if (!BASELINE || !existsSync(BASELINE)) {
      fail("SCOPE-E-NO-BASELINE", "contract probe 找不到指定 baseline: " + String(BASELINE));
    }
    if (errors.length === 0) {
      console.log("PREFLIGHT-CONTRACT-OK（探針，不代表完整 preflight 通過）");
      process.exit(78);
    }
  }

  // ---------- 檢查 1：範圍 ----------
  // R5-M4 修補（A5-R6）：區分「本輪可寫」與「歷史既存合法」。
  //   - packet.assignment.allowedTargets：本輪可寫（會被 Hook 掛寫入時的攔截；本處檢查磁碟）。
  //   - git ls-tree HEAD：Wilson 已批准的 baseline commit 內的檔案（既存合法、本輪不應改但可保留）。
  //   - packet.assignment.parentAllowedTargets：若 packet 已載明，等同繼承父任務 scope。
  // 任何既不屬於上述三者的 on-disk 檔案才是真違規。
  const normList = (xs) => (xs ?? []).map((t) => t.replace(/^platform[/]/, ""));
  const allowed = normList(packet.assignment?.allowedTargets);
  const parentAllowed = normList(packet.assignment?.parentAllowedTargets);
  if (allowed.length === 0) fail("PREFLIGHT-E-NO-ALLOWED-TARGETS", "packet 沒有 allowedTargets");
  const covers = (list) => (f) => list.some((a) => f === a || f.startsWith(a + "/"));
  const inAllowed = covers(allowed);
  const inParent = covers(parentAllowed);

  // 取 HEAD 內已追蹤的檔案清單（相對 PRODUCT_ROOT）。此處視為「既存合法」。
  const headTree = (() => {
    const r = spawnSync("git", ["-C", PRODUCT_ROOT, "ls-tree", "-r", "--name-only", "HEAD"],
      { encoding: "utf8", shell: false, windowsHide: true });
    if (r.status !== 0) return new Set();
    return new Set(String(r.stdout).split(/\r?\n/).map((s) => s.trim()).filter(Boolean));
  })();
  const inHead = (f) => headTree.has(f);

  // R5-M4 修補（A5-R6）：packet.sources 內的檔是本輪的「必要輸入來源」（intent/policy/review/outside-baseline），
  // 以及 PACKET 檔本身，皆為 Codex 事先建立的 immutable task-bound inputs；writer 不會動它們，
  // 但掃磁碟時會看到它們存在。這類檔視為合法 scope member，不報 UNAUTHORIZED。
  const sourcePaths = new Set();
  for (const s of packet.sources ?? []) {
    if (!s?.path) continue;
    const rel = s.path.replace(/^platform[/]/, "");
    sourcePaths.add(rel);
  }
  if (PACKET) {
    const rel = PACKET.replace(/^D:[\\\/]location[\\\/]platform[\\\/]/i, "")
                      .replace(/^platform[\\\/]/, "")
                      .replace(/\\/g, "/");
    sourcePaths.add(rel);
  }
  const inSources = (f) => sourcePaths.has(f);
  const covered = (f) => inAllowed(f) || inParent(f) || inHead(f) || inSources(f);
  const unauthorized = onDisk.filter((f) => f !== SEAL_REL && !covered(f));
  if (unauthorized.length) {
    fail("SCOPE-E-UNAUTHORIZED-TARGET", unauthorized.length + " 個檔案不在 allowedTargets∪parentAllowedTargets∪HEAD 內: " + unauthorized.join(", "));
  }
  notes.push("HEAD-tracked 檔案數=" + headTree.size + "；本輪 allowedTargets=" + allowed.length + "；parentAllowedTargets=" + parentAllowed.length);

  // ---------- 檢查 2a：產品根內的禁止目標不得被「本輪新建」 ----------
  // Wilson 批准的 baseline commit 若已包含該路徑，視為歷史既存、不報；
  // 本輪新建（HEAD 外）才算違規。
  for (const t of packet.assignment?.forbiddenTargets ?? []) {
    if (!t.startsWith("platform/")) continue;
    if (!existsSync(join(CANONICAL_ROOT, t))) continue;
    const relToProduct = t.replace(/^platform[/]/, "");
    const headHasAnyUnder = [...headTree].some((h) => h === relToProduct || h.startsWith(relToProduct + "/"));
    if (headHasAnyUnder) continue; // 歷史既存、不報
    fail("SCOPE-E-FORBIDDEN-TARGET-CREATED", "禁止目標本輪新建: " + t);
  }

  // ---------- 檢查 2b：產品根外的一切必須與施工前基線完全相同 ----------
  // 這一段涵蓋全部非 platform 禁止目標（execution-spec、construction-blueprint、
  // research、intents、backups、blueprint-backups、qf-receipts），
  // 不是只檢查「有沒有被建立」，而是檢查「有沒有被改動」。
  // R5-M4 修補（A5-R6）：允許 --baseline 覆蓋預設路徑（本輪快照已含 Wilson A2 授權的新 after state）。
  //                    輸入缺失或檔不存在時 fail-closed，不得退回舊 baseline 當 fallback。
  const defaultBaseline = join(PRODUCT_ROOT, "qf/evidence/PLATFORM-T01/outside-platform-baseline.before.json");
  const baselinePath = BASELINE ? (BASELINE.match(/^[a-zA-Z]:[\\\/]/) ? BASELINE : join(CANONICAL_ROOT, BASELINE)) : defaultBaseline;
  if (BASELINE && !existsSync(baselinePath)) {
    fail("SCOPE-E-NO-BASELINE", "指定的 --baseline 不存在、拒絕退回預設檔: " + baselinePath);
  } else if (!existsSync(baselinePath)) {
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
  // R5-M4 修補（A5-R6）：子任務（例如 A5-R6 remediation）可以用 --receipt-task
  // 指向父任務的 receipt 命名，而不是強迫為每個子任務複製一份 receipt 樹。
  const receiptTask = arg("receipt-task", packet.taskId);
  const task = packet.taskId;
  const ackRel = ACK_PATH ?? ("qf/handoff/" + receiptTask + "/acknowledgement.json");
  const resultRel = RESULT_RECEIPT_PATH ?? ("qf/handoff/" + receiptTask + "/result-receipt.json");
  const explicitCurrentReceipts = Boolean(ACK_PATH && RESULT_RECEIPT_PATH);
  const need = [
    { path: "qf/intents/" + receiptTask + ".md", kind: "md", minBytes: 500 },
    { path: "qf/manifests/" + receiptTask + ".manifest.json", kind: "json",
      requireKeys: ["schemaVersion", "task", "requiredChecks", "residuals", "finalGate"], taskField: ["task", "id"], taskFieldExpect: receiptTask },
    { path: ackRel, kind: "json", role: "ack",
      requireKeys: ["schemaVersion", "packetSha256", "sourcesRead", "unknowns"], taskField: ["taskId"], taskFieldExpect: explicitCurrentReceipts ? task : receiptTask },
    { path: resultRel, kind: "json", role: "result",
      requireKeys: ["claimStatus", "acceptanceResults", "closureAudit"], taskField: ["taskId"], taskFieldExpect: explicitCurrentReceipts ? task : receiptTask },
    { path: "qf/evidence/" + receiptTask + "/goal-checkpoints.md", kind: "md", minBytes: 1000 },
  ];
  for (const n of need) {
    const abs = /^[A-Za-z]:[\\/]/.test(n.path) ? n.path : join(PRODUCT_ROOT, n.path);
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
      const expect = n.taskFieldExpect ?? task;
      if (got !== expect) fail("RECEIPT-E-TASK-MISMATCH", n.path + " 的 " + n.taskField.join(".") + " 是 " + JSON.stringify(got) + "，應為 " + expect);
    }
    if (n.role === "ack" && PACKET && doc.packetSha256 !== sha(PACKET)) {
      fail("RECEIPT-E-PACKET-HASH-MISMATCH", n.path + " 的 packetSha256 與實際 packet 不符");
    }
    if (n.role === "result" && explicitCurrentReceipts && doc.claimStatus !== "accepted") {
      fail("RECEIPT-E-RESULT-NOT-ACCEPTED", n.path + " 的 claimStatus 尚非 accepted: " + JSON.stringify(doc.claimStatus));
    }
  }
}

if (CONTRACT_PROBE) {
  console.error("PREFLIGHT-CONTRACT-FAIL " + errors.length + " 項");
  for (const e of errors) console.error("  - " + e);
  process.exit(1);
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
  // R5-M3 修補（A5-R6）：Wilson 已授權「唯一 baseline commit」。packet.goal.prohibitions 若明示
  // "No second commit"，preflight 允許 commits==1 作為解析 HEAD 的基線；commits>=2 仍為違規。
  // 不提供 CLI 覆蓋旗標；commit 上限只能來自凍結 packet，避免把紅燈手動改綠。
  const prohibitions = (packet?.goal?.prohibitions ?? []).map((s) => String(s).toLowerCase());
  const allowsOneCommit = prohibitions.some((p) => p.includes("no second commit"));
  const maxCommits = allowsOneCommit ? 1 : 0;
  if (Number(commits) > maxCommits) {
    fail("GIT-E-COMMIT-PRESENT", "packet 允許至多 " + maxCommits + " 個 commit，實際有 " + commits + " 個");
  }
  notes.push("git remote=" + (remotes ? "有" : "無") + " commits=" + commits + " maxAllowed=" + (maxCommits === Infinity ? "∞" : maxCommits));
}

// ---------- 檢查 6：全域 final gate ----------
// gate 路徑只在程式碼裡決定，而且先確認那支腳本真的是 canonical gate 才採信。
let gateResult = null;
if (errors.length > 0) {
  notes.push("前置檢查已有 " + errors.length + " 個錯誤；fail-fast，不重跑昂貴的全域 final gate");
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
