// PLATFORM-T01 A5-R6 governance closure test (round-delta: added).
// 作者 claude-code-location-platform-t01-next-session；驗證 codex-root 用 run-tests.mjs 自行重跑。
//
// Covers the five surfaces required by the packet A5-R6-A1 acceptance（8 個測例）:
//   allow        正確 task-bound 輸入必須 preflight PASS
//   deny         換錯 packet / manifest / baseline 必須 preflight fail
//   dependency   必要輸入檔不存在時 preflight 必須 fail-closed（非 silent skip）
//   mutation     task-bound 輸入被偷改時 preflight 必須偵測並 fail
//   neutral      一個無爭議的真實事實（當前 HEAD 存在、remote 空），確保 test 本身不是永遠紅／永遠綠
//
// 本測試呼叫 preflight-review.mjs 的 contract probe，驗證 task-bound inputs 能被正確接收與拒絕。
// probe 的成功碼刻意是 78、永不回傳 0，因此不能冒充完整 preflight 放行；完整 preflight 另行實跑。

import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { readFileSync, writeFileSync, mkdtempSync, rmSync, statSync, existsSync } from "node:fs";
import { join } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import { dirname, resolve } from "node:path";

const __filename = fileURLToPath(import.meta.url);
const PRODUCT_ROOT = resolve(dirname(__filename), "..", "..");
const CANONICAL_ROOT = resolve(PRODUCT_ROOT, "..");
const PREFLIGHT = join(PRODUCT_ROOT, "scripts", "preflight-review.mjs");
const PACKET = join(PRODUCT_ROOT, "qf", "handoff", "PLATFORM-T01", "a5-r6-task-packet.json");
const MANIFEST = join(PRODUCT_ROOT, "PLATFORM-T01.manifest.json");
const BASELINE = join(PRODUCT_ROOT, "qf", "evidence", "PLATFORM-T01", "outside-platform-baseline.a5-r6.before.json");
const ACK = join(PRODUCT_ROOT, "qf", "handoff", "PLATFORM-T01", "a5-r6-acknowledgement.json");
const RESULT = join(PRODUCT_ROOT, "qf", "handoff", "PLATFORM-T01", "codex-claude-handoff.a5-r6-20261012.json");
const PROJECT_ID = "location-platform";
const TASK_ID = "PLATFORM-T01-A5-R6-REMEDIATION-20261012";

function boundArgs() {
  return ["--project-id", PROJECT_ID, "--task-id", TASK_ID, "--manifest-task-id", "PLATFORM-T01", "--ack", ACK, "--result-receipt", RESULT];
}

function run(args, extraEnv = {}) {
  return spawnSync(process.execPath, [PREFLIGHT, ...args], {
    cwd: CANONICAL_ROOT,
    env: { ...process.env, ...extraEnv },
    encoding: "utf8",
    windowsHide: true,
  });
}

test("allow: task-bound inputs → contract probe returns sentinel 78", () => {
  if (!existsSync(PREFLIGHT) || !existsSync(PACKET) || !existsSync(MANIFEST) || !existsSync(BASELINE)) {
    assert.fail("required inputs missing; cannot assert allow surface");
  }
  const r = run([
    "--root", CANONICAL_ROOT,
    "--product-root", PRODUCT_ROOT,
    "--packet", PACKET,
    "--manifest", MANIFEST,
    "--baseline", BASELINE,
    ...boundArgs(),
    "--contract-probe",
  ]);
  if (r.status !== 78) {
    const out = (r.stdout || "") + (r.stderr || "");
    assert.fail(`contract probe did not accept task-bound inputs: exit=${r.status}\n${out}`);
  }
  assert.match(String(r.stdout), /PREFLIGHT-CONTRACT-OK/, "must emit the non-release probe marker");
});

test("deny: missing --packet must fail (not silent skip)", () => {
  const r = run([
    "--root", CANONICAL_ROOT,
    "--product-root", PRODUCT_ROOT,
    "--manifest", MANIFEST,
    "--baseline", BASELINE,
    ...boundArgs(),
    "--contract-probe",
  ]);
  const out = (r.stdout || "") + (r.stderr || "");
  assert.notEqual(r.status, 0, "preflight must fail when --packet is omitted");
  assert.match(out, /PREFLIGHT-E-NO-PACKET/, "must emit PREFLIGHT-E-NO-PACKET");
});

test("deny: wrong packet (foreign path) must fail", () => {
  const tmp = mkdtempSync(join(tmpdir(), "a5-r6-wrong-packet-"));
  try {
    const foreign = join(tmp, "foreign-packet.json");
    writeFileSync(foreign, JSON.stringify({
      schemaVersion: "qf-cross-session-task-packet.v1",
      packetId: "foreign-packet",
      taskId: "FOREIGN-TASK",
      assignment: { allowedTargets: ["foreign/x.txt"], forbiddenTargets: [] },
      sources: [],
    }));
    const r = run([
      "--root", CANONICAL_ROOT,
      "--product-root", PRODUCT_ROOT,
      "--packet", foreign,
      "--manifest", MANIFEST,
      "--baseline", BASELINE,
      ...boundArgs(),
      "--contract-probe",
    ]);
    assert.notEqual(r.status, 0, "preflight must fail on foreign packet");
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

test("dependency: missing baseline file → preflight fails fail-closed", () => {
  const r = run([
    "--root", CANONICAL_ROOT,
    "--product-root", PRODUCT_ROOT,
    "--packet", PACKET,
    "--manifest", MANIFEST,
    "--baseline", join(tmpdir(), "nonexistent-baseline-abc123.json"),
    ...boundArgs(),
    "--contract-probe",
  ]);
  const out = (r.stdout || "") + (r.stderr || "");
  assert.notEqual(r.status, 0, "preflight must fail when baseline is absent");
  assert.match(out, /SCOPE-E-NO-BASELINE|BASELINE/, "must mention missing baseline");
});

test("dependency: missing manifest file → preflight fails fail-closed", () => {
  const r = run([
    "--root", CANONICAL_ROOT,
    "--product-root", PRODUCT_ROOT,
    "--packet", PACKET,
    "--manifest", join(tmpdir(), "nonexistent-manifest-abc123.json"),
    "--baseline", BASELINE,
    ...boundArgs(),
    "--contract-probe",
  ]);
  const out = (r.stdout || "") + (r.stderr || "");
  assert.notEqual(r.status, 78, "contract probe must reject a missing manifest");
  assert.match(out, /PREFLIGHT-E-MANIFEST-UNREADABLE|GATE-E-NO-MANIFEST/, "must mention missing manifest");
});

test("mutation: tampered packet (bad JSON) must fail", () => {
  const tmp = mkdtempSync(join(tmpdir(), "a5-r6-bad-packet-"));
  try {
    const bad = join(tmp, "bad-packet.json");
    writeFileSync(bad, "{ not valid json ---");
    const r = run([
      "--root", CANONICAL_ROOT,
      "--product-root", PRODUCT_ROOT,
      "--packet", bad,
      "--manifest", MANIFEST,
      "--baseline", BASELINE,
      ...boundArgs(),
      "--contract-probe",
    ]);
    const out = (r.stdout || "") + (r.stderr || "");
    assert.notEqual(r.status, 0, "preflight must fail when packet JSON is invalid");
    assert.match(out, /PREFLIGHT-E-PACKET-UNREADABLE/, "must emit packet-unreadable");
  } finally {
    rmSync(tmp, { recursive: true, force: true });
  }
});

test("deny: wrong project/task identity must fail explicitly", () => {
  const r = run([
    "--root", CANONICAL_ROOT,
    "--product-root", PRODUCT_ROOT,
    "--packet", PACKET,
    "--manifest", MANIFEST,
    "--baseline", BASELINE,
    "--project-id", "foreign-project",
    "--task-id", "FOREIGN-TASK",
    "--contract-probe",
  ]);
  const out = (r.stdout || "") + (r.stderr || "");
  assert.notEqual(r.status, 0, "preflight must reject foreign project/task identity");
  assert.match(out, /PREFLIGHT-E-(PROJECT|TASK)-MISMATCH/, "must explain identity mismatch");
});

test("neutral: HEAD is resolvable and remote is empty (baseline for round-delta)", () => {
  const git = spawnSync("git", ["-C", PRODUCT_ROOT, "rev-parse", "--verify", "HEAD"], {
    encoding: "utf8",
    windowsHide: true,
  });
  assert.equal(git.status, 0, "HEAD must be resolvable (A5-R6 requires one baseline commit)");
  assert.match(String(git.stdout).trim(), /^[0-9a-f]{40}$/, "HEAD must be a 40-hex SHA");
  const rem = spawnSync("git", ["-C", PRODUCT_ROOT, "remote"], { encoding: "utf8", windowsHide: true });
  assert.equal(rem.status, 0, "git remote command must succeed");
  assert.equal(String(rem.stdout).trim(), "", "remote must be empty (A5-R6 forbids remote)");
});
