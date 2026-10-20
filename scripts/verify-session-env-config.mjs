import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawnSync } from "node:child_process";

const root = "D:/location";
const settingsPath = `${root}/.claude/settings.local.json`;
const expected = {
  QF_PROJECT_ID: "location-platform",
  // A5-R6（2026-10-12）：改綁到新 remediation intent，取代已完結的 A5-R5 closure intent。
  QF_INTENT_SPEC: "D:/location/intents/PLATFORM-T01-A5-R6-REMEDIATION-20261012.md",
};
const hook = "C:/Users/Administrator/.claude/hooks/pretool-intent-gate.sh";
const bash = process.env.CLAUDE_CODE_GIT_BASH_PATH || "C:/Program Files/Git/bin/bash.exe";
const protectedTarget = "D:/location/.claude/settings.local.json";
const payload = JSON.stringify({ tool_input: { file_path: protectedTarget } });

function fail(code, detail = "") {
  console.error(`${code}${detail ? `: ${detail}` : ""}`);
  process.exit(1);
}

function readSettings(file) {
  if (!fs.existsSync(file)) fail("ENV_CONFIG_MISSING", file);
  let value;
  try {
    value = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (error) {
    fail("ENV_CONFIG_JSON_INVALID", error.message);
  }
  if (!value || typeof value !== "object" || Array.isArray(value)) fail("ENV_CONFIG_ROOT_INVALID");
  if (!value.env || typeof value.env !== "object" || Array.isArray(value.env)) fail("ENV_CONFIG_ENV_MISSING");
  const actualKeys = Object.keys(value.env).sort();
  const expectedKeys = Object.keys(expected).sort();
  if (JSON.stringify(actualKeys) !== JSON.stringify(expectedKeys)) fail("ENV_CONFIG_EXTRA_OR_MISSING_KEYS", actualKeys.join(","));
  for (const [key, wanted] of Object.entries(expected)) {
    if (value.env[key] !== wanted) fail("ENV_CONFIG_VALUE_MISMATCH", `${key}=${String(value.env[key])}`);
  }
  return value;
}

function intentField(text, name) {
  const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = "^[ \\t]*[-*]?[ \\t]*`?" + escaped + "`?[ \\t]*[:：][ \\t]*(.*?)[ \\t]*$";
  const match = text.match(new RegExp(pattern, "mi"));
  return match ? match[1].trim().replace(/^`|`$/g, "") : "";
}

function verifyIntent(intentPath) {
  if (!fs.existsSync(intentPath)) fail("ENV_INTENT_MISSING", intentPath);
  const text = fs.readFileSync(intentPath, "utf8");
  if (intentField(text, "projectId") !== expected.QF_PROJECT_ID) fail("ENV_INTENT_PROJECT_MISMATCH");
  if (intentField(text, "canonicalRoot").replaceAll("\\", "/") !== root) fail("ENV_INTENT_ROOT_MISMATCH");
  if (intentField(text, "status").toLowerCase() !== "frozen") fail("ENV_INTENT_STATUS_INVALID");
  const expires = intentField(text, "expiresAt");
  const deadline = Date.parse(expires);
  if (!expires || !Number.isFinite(deadline) || deadline <= Date.now()) fail("ENV_INTENT_EXPIRED_OR_INVALID");
  const exact = text.match(/^##\s*(?:精確目標|Exact targets)\s*$([\s\S]*?)(?=^##\s|(?![\s\S]))/mi);
  if (!exact || !exact[1].replaceAll("\\", "/").toLowerCase().includes(protectedTarget.toLowerCase())) {
    fail("ENV_INTENT_PROTECTED_TARGET_MISSING");
  }
}

function runHook(extraEnv) {
  const env = { ...process.env };
  delete env.QF_PROJECT_ID;
  delete env.QF_INTENT_SPEC;
  Object.assign(env, extraEnv);
  return spawnSync(bash, [hook], { cwd: root, env, input: payload, encoding: "utf8" });
}

function verifyInstalled() {
  const settings = readSettings(settingsPath);
  verifyIntent(settings.env.QF_INTENT_SPEC);
  const allow = runHook(settings.env);
  if (allow.status !== 0) fail("ENV_HOOK_ALLOW_FAILED", `${allow.status} ${allow.stderr}`);
  const deny = runHook({});
  if (deny.status !== 2 || !`${deny.stdout}${deny.stderr}`.includes("QF-INTENT-PROJECT-SPEC-UNSET")) {
    fail("ENV_HOOK_DENY_FAILED", `${deny.status} ${deny.stderr}`);
  }
}

function selftest() {
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), "qf-session-env-"));
  try {
    const good = path.join(temp, "good.json");
    fs.writeFileSync(good, JSON.stringify({ env: expected }), "utf8");
    readSettings(good);
    const mutations = [
      {},
      { env: {} },
      { env: { ...expected, QF_PROJECT_ID: "foreign-project" } },
      { env: { ...expected, QF_INTENT_SPEC: "D:/foreign/intent.md" } },
      { env: { ...expected, QF_FORCE_ALLOW: "1" } },
    ];
    let rejected = 0;
    for (const [index, mutation] of mutations.entries()) {
      const file = path.join(temp, `mutation-${index}.json`);
      fs.writeFileSync(file, JSON.stringify(mutation), "utf8");
      const child = spawnSync(process.execPath, [fileURLToPath(import.meta.url), "--check-file", file], { encoding: "utf8" });
      const diagnostic = `${child.stdout || ""}${child.stderr || ""}`;
      if (child.status === 1 && diagnostic.includes("ENV_CONFIG_")) rejected += 1;
    }
    const intentSource = fs.readFileSync(expected.QF_INTENT_SPEC, "utf8");
    const intentMutations = [
      intentSource.replace(/^- status:\s*`?frozen`?/mi, "- status: `draft`"),
      intentSource.replace(/^- expiresAt:.*$/mi, "- expiresAt: `2000-01-01T00:00:00+00:00`"),
    ];
    let intentRejected = 0;
    for (const [index, content] of intentMutations.entries()) {
      const file = path.join(temp, `intent-mutation-${index}.md`);
      fs.writeFileSync(file, content, "utf8");
      const child = spawnSync(process.execPath, [fileURLToPath(import.meta.url), "--check-intent", file], { encoding: "utf8" });
      const diagnostic = `${child.stdout || ""}${child.stderr || ""}`;
      if (child.status === 1 && diagnostic.includes("ENV_INTENT_")) intentRejected += 1;
    }
    const total = mutations.length + intentMutations.length;
    const totalRejected = rejected + intentRejected;
    if (totalRejected !== total) fail("ENV_MUTATION_SURVIVED", `${totalRejected}/${total}`);
    console.log(`session-env-selftest mutations=${totalRejected}/${total}`);
  } finally {
    fs.rmSync(temp, { recursive: true, force: true });
  }
}

const checkIndex = process.argv.indexOf("--check-file");
if (checkIndex >= 0) {
  readSettings(process.argv[checkIndex + 1]);
  process.exit(0);
}
const intentCheckIndex = process.argv.indexOf("--check-intent");
if (intentCheckIndex >= 0) {
  verifyIntent(process.argv[intentCheckIndex + 1]);
  process.exit(0);
}

verifyInstalled();
if (process.argv.includes("--selftest")) selftest();
console.log("QF_SESSION_ENV_OK");
