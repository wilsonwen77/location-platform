#!/usr/bin/env node
// A5 建：非遞迴 manifest static schema check 腳本
// Codex R4 A4-V5-M1 remediation：取代 node -e 內嵌 code（gate 要求 argv[1] 是 repo 內真實 script 檔案）
// 不 call preflight、不 call global gate、純靜態結構驗證
import fs from "node:fs";

function arg(name, fallback) {
  const i = process.argv.indexOf("--" + name);
  return i === -1 ? fallback : process.argv[i + 1];
}

const MANIFEST = arg("manifest", "PLATFORM-T01.manifest.json");
const errors = [];

try {
  const raw = fs.readFileSync(MANIFEST, "utf8");
  const m = JSON.parse(raw);

  const required = [
    "schemaVersion",
    "task",
    "scope",
    "evidence",
    "requiredChecks",
    "closureAudit",
    "fourSideValidation",
    "selfAssessment",
    "roundDeltaTest",
  ];
  for (const k of required) {
    if (!(k in m)) errors.push(`MISSING_FIELD: ${k}`);
  }

  if (m.scope) {
    if (!Array.isArray(m.scope.unexpectedTargets)) errors.push("INVALID_SCOPE_UNEXPECTED");
    if (!Array.isArray(m.scope.outsideProductRootWrites)) errors.push("INVALID_SCOPE_OUTSIDE_WRITES");
    if (!m.scope.outsideProductRootVerification) errors.push("MISSING_SCOPE_OUTSIDE_VERIFICATION");
  }

  if (m.requiredChecks) {
    for (const key of ["MT1", "MT2", "MT3"]) {
      if (!m.requiredChecks[key]) errors.push(`MISSING_${key}`);
      else if (!Array.isArray(m.requiredChecks[key].command)) errors.push(`INVALID_${key}_COMMAND`);
    }
  }

  if (m.roundDeltaTest) {
    if (!m.roundDeltaTest.testPath) errors.push("MISSING_ROUND_DELTA_TEST_PATH");
    if (!m.roundDeltaTest.requiredCheckId) errors.push("MISSING_ROUND_DELTA_CHECK_ID");
    if (!m.roundDeltaTest.coverage) errors.push("MISSING_ROUND_DELTA_COVERAGE");
    else {
      for (const dim of ["allow", "deny", "dependency", "mutation"]) {
        if (m.roundDeltaTest.coverage[dim] !== true) errors.push(`ROUND_DELTA_COVERAGE_${dim.toUpperCase()}_FALSE`);
      }
    }
  }

  if (errors.length === 0) {
    // R5-m1 修補（A5-R6）：MT2 是 partial / static-schema check，不等於 final gate。
    // 任何讀本 script PASS 的人必須在同一輸出內看到此邊界，不能把它誤當作全域可用性證明。
    console.log("MT2-STATIC-CHECK: PASS (partial / static-schema only; NOT a substitute for the global Quality Federation final gate)");
    console.log(`  manifest: ${MANIFEST}`);
    console.log(`  schema: ${m.schemaVersion}`);
    console.log(`  task: ${m.task?.id}`);
    console.log(`  scope: static schema shape only — does NOT run tests, NOT compute evidence freshness, NOT verify L4 ledger, NOT execute roundDeltaTest; use \`bash ~/.claude/scripts/quality-check.sh --manifest <path>\` for the authoritative gate.`);
    process.exit(0);
  }
} catch (e) {
  errors.push("PARSE_ERROR: " + e.message);
}

console.error("MT2-STATIC-CHECK: FAIL (partial / static-schema only; a FAIL here means the manifest is already malformed before any dynamic check)");
for (const e of errors) console.error("  - " + e);
process.exit(1);
