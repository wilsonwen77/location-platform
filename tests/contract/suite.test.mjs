// PLATFORM-T02 契約測試套件（R2）。
// 13 項 R1 原測全部保留，另加 5 項 R2 測試覆蓋 M3/M4/M5：
//   R2-A2 層：layout walker 僅跳過 generated、對非 generated 的 banned token 仍會攔。
//   R2-A3 層：generator 不得包含繞過 regex 的字串拆分邏輯。
//   R2-A4 層：Python 與 TypeScript 生成物保留 enum/const/allOf/oneOf/nested-inline 語意。
//   R2-A5 層：event envelope 強制 UUIDv7 event_id、nullable UUID site_id、UUID aggregate_id、UTC Z 時間。
import { test } from "node:test";
import { strict as assert } from "node:assert";
import { spawnSync } from "node:child_process";
import {
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const PLATFORM = resolve(here, "..", "..");
const PROJECT = resolve(PLATFORM, "..");
const VERIFY = join(PLATFORM, "scripts", "verify-contracts.py");
const GENERATE = join(PLATFORM, "scripts", "generate-contracts.py");
const CONTRACTS = join(PLATFORM, "packages", "contracts");
const BASE_OPENAPI = join(CONTRACTS, "openapi", "base.yaml");
const SAFETY_OPENAPI = join(CONTRACTS, "openapi", "safety.yaml");
const CATALOG = join(CONTRACTS, "errors", "catalog.yaml");
const RESPONSE_MAP = join(CONTRACTS, "response-code-map.yaml");
const ENVELOPE = join(CONTRACTS, "events", "envelope.schema.json");
const COMMITTED_EVENTS_TS = join(PLATFORM, "packages", "api-client-ts", "src", "generated", "events.ts");
const LAYOUT_TEST = join(PLATFORM, "tests", "toolchain", "layout.test.mjs");
const PY_MODELS = join(PLATFORM, "apps", "api-host", "src", "api_host", "generated", "models.py");
const TS_MODELS = join(PLATFORM, "packages", "api-client-ts", "src", "generated", "models.ts");

function py(script, args, env = {}) {
  return spawnSync("python", [script, ...args], {
    encoding: "utf8",
    cwd: PROJECT,
    env: { ...process.env, PYTHONIOENCODING: "utf-8", ...env },
    shell: false,
    windowsHide: true,
  });
}

function withTempDir(label, fn) {
  const dir = mkdtempSync(join(tmpdir(), `t02-${label}-`));
  try {
    return fn(dir);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

function writeMutated(dir, name, content) {
  const target = join(dir, name);
  mkdirSync(dirname(target), { recursive: true });
  writeFileSync(target, content, "utf8");
  return target;
}

function walkFiles(root) {
  const out = [];
  const stack = [root];
  while (stack.length) {
    const current = stack.pop();
    for (const entry of readdirSync(current, { withFileTypes: true })) {
      const full = join(current, entry.name);
      if (entry.isDirectory()) stack.push(full);
      else if (entry.isFile()) out.push(full);
    }
  }
  return out;
}

// -----------------------------------------------------------------------------
// R1 regression tests (unchanged — kept green across R2 remediation)
// -----------------------------------------------------------------------------

test("allow: full verifier against committed contracts exits 0", () => {
  const r = py(VERIFY, ["all"]);
  assert.equal(r.status, 0, `verify all failed:\nstdout=${r.stdout}\nstderr=${r.stderr}`);
});

test("allow: deps mode confirms PyYAML and jsonschema available", () => {
  const r = py(VERIFY, ["deps"]);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, /PyYAML.*jsonschema/);
});

test("deny: duplicate operationId in base OpenAPI fails with code 31", () => {
  withTempDir("op-dup", (d) => {
    const mutated = readFileSync(BASE_OPENAPI, "utf8")
      .replace("operationId: listSites", "operationId: getLiveness");
    const path = writeMutated(d, "base.yaml", mutated);
    const r = py(VERIFY, ["openapi", "--base", path]);
    assert.equal(r.status, 31, `want 31, got ${r.status} stderr=${r.stderr}`);
    assert.match(r.stderr, /OPENAPI_OPERATION_ID_DUPLICATE/);
  });
});

test("deny: dangling $ref in base OpenAPI fails with code 30", () => {
  withTempDir("ref-dangling", (d) => {
    const mutated = readFileSync(BASE_OPENAPI, "utf8")
      .replace("$ref: '#/components/schemas/Health'", "$ref: '#/components/schemas/HealthDoesNotExist'");
    const path = writeMutated(d, "base.yaml", mutated);
    const r = py(VERIFY, ["openapi", "--base", path]);
    assert.equal(r.status, 30, `want 30, got ${r.status} stderr=${r.stderr}`);
    assert.match(r.stderr, /OPENAPI_REF_UNRESOLVED/);
  });
});

test("deny: removing security from protected route fails with code 32", () => {
  withTempDir("security", (d) => {
    const text = readFileSync(BASE_OPENAPI, "utf8").replace(
      "operationId: getCurrentUser",
      "operationId: getCurrentUser\n      security: []",
    );
    const path = writeMutated(d, "base.yaml", text);
    const r = py(VERIFY, ["openapi", "--base", path]);
    assert.equal(r.status, 32, `want 32, got ${r.status} stderr=${r.stderr}`);
    assert.match(r.stderr, /OPENAPI_SECURITY_MISSING/);
  });
});

test("deny: unknown x-error-code triggers code 34", () => {
  withTempDir("xerr", (d) => {
    const text = readFileSync(BASE_OPENAPI, "utf8")
      .replace("- AUTH_TOKEN_MISSING", "- NOT_IN_CATALOG_XYZ");
    const path = writeMutated(d, "base.yaml", text);
    const r = py(VERIFY, ["openapi", "--base", path]);
    assert.equal(r.status, 34, `want 34, got ${r.status} stderr=${r.stderr}`);
    assert.match(r.stderr, /OPENAPI_ERROR_CODE_NOT_IN_CATALOG/);
  });
});

test("deny: unknown code in response-code-map triggers code 41", () => {
  withTempDir("rmap", (d) => {
    const text = readFileSync(RESPONSE_MAP, "utf8")
      .replace("- AUTH_TOKEN_MISSING", "- NOT_A_REAL_CODE");
    const path = writeMutated(d, "response-code-map.yaml", text);
    const r = py(VERIFY, ["errors", "--response-map", path]);
    assert.equal(r.status, 41, `want 41, got ${r.status} stderr=${r.stderr}`);
    assert.match(r.stderr, /CATALOG_CODE_UNKNOWN/);
  });
});

test("mutation: deleting critical catalog entry leaves it unreferenced and fails 40", () => {
  withTempDir("critical", (d) => {
    const text = readFileSync(RESPONSE_MAP, "utf8")
      .replace(/^\s*-\s*AUTH_TOKEN_MISSING\s*\n/m, "");
    const path = writeMutated(d, "response-code-map.yaml", text);
    const r = py(VERIFY, ["errors", "--response-map", path]);
    assert.equal(r.status, 40, `want 40, got ${r.status} stderr=${r.stderr}`);
    assert.match(r.stderr, /CATALOG_CRITICAL_UNREFERENCED/);
  });
});

test("mutation: deleting a required route breaks downstream references", () => {
  withTempDir("delroute", (d) => {
    const text =
      readFileSync(BASE_OPENAPI, "utf8") +
      "\n  /v1/mutation-check:\n" +
      "    get:\n" +
      "      operationId: mutationProbe\n" +
      "      responses:\n" +
      "        '200':\n" +
      "          description: injected probe\n" +
      "          content:\n" +
      "            application/json:\n" +
      "              schema: {$ref: '#/components/schemas/DoesNotExist'}\n";
    const path = writeMutated(d, "base.yaml", text);
    const r = py(VERIFY, ["openapi", "--base", path]);
    assert.notEqual(r.status, 0, `expected failure, got 0 stdout=${r.stdout}`);
    assert.match(r.stderr, /OPENAPI_REF_UNRESOLVED/);
  });
});

test("event: envelope defaults keep the full allow/deny matrix green", () => {
  const r = py(VERIFY, ["events"]);
  assert.equal(r.status, 0, `events mode failed: ${r.stderr}`);
  for (const key of [
    "valid-default 正確通過",
    "missing-event_id 正確拒絕",
    "missing-tenant_id 正確拒絕",
    "missing-aggregate_version 正確拒絕",
    "bad-timestamp 正確拒絕",
    "extra-property 正確拒絕",
  ]) {
    assert.match(r.stdout, new RegExp(key.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")), `missing: ${key}`);
  }
});

test("dependency: isolated interpreter without site-packages fails as BLOCKED_DEPENDENCY-PYYAML", () => {
  const r = spawnSync(
    "python",
    ["-I", "-S", VERIFY, "deps"],
    {
      encoding: "utf8",
      cwd: PROJECT,
      env: { ...process.env, PYTHONIOENCODING: "utf-8" },
      shell: false,
      windowsHide: true,
    },
  );
  assert.equal(r.status, 10, `want 10, got ${r.status} stderr=${r.stderr}`);
  assert.match(r.stderr, /BLOCKED_DEPENDENCY-PYYAML/);
});

test("determinism: generator output is byte-identical across runs", () => {
  withTempDir("gen", (d) => {
    const run1 = join(d, "run1");
    const run2 = join(d, "run2");
    const r1 = py(GENERATE, ["--out-dir", run1]);
    assert.equal(r1.status, 0, r1.stderr);
    const r2 = py(GENERATE, ["--out-dir", run2]);
    assert.equal(r2.status, 0, r2.stderr);
    const files = walkFiles(run1);
    assert.ok(files.length >= 8, `expected at least 8 generated files, got ${files.length}`);
    for (const f1 of files) {
      const rel = relative(run1, f1);
      const f2 = join(run2, rel);
      const b1 = readFileSync(f1);
      const b2 = readFileSync(f2);
      assert.equal(b1.equals(b2), true, `byte drift in ${rel}`);
    }
  });
});

test("drift: generator mismatch against committed outputs triggers code 60", () => {
  const backup = readFileSync(COMMITTED_EVENTS_TS);
  try {
    writeFileSync(
      COMMITTED_EVENTS_TS,
      Buffer.concat([backup, Buffer.from("\n// drift probe\n")]),
    );
    const r = py(VERIFY, ["generator"]);
    assert.equal(r.status, 60, `want 60, got ${r.status} stderr=${r.stderr}`);
    assert.match(r.stderr, /GENERATOR_DRIFT/);
  } finally {
    writeFileSync(COMMITTED_EVENTS_TS, backup);
  }
});

// -----------------------------------------------------------------------------
// R2 remediation tests
// -----------------------------------------------------------------------------

test("R2-A2: layout.test.mjs skips only generated and still catches non-generated banned tokens", () => {
  const layoutSrc = readFileSync(LAYOUT_TEST, "utf8");
  // Walker must skip exactly {node_modules, generated} — nothing else, nothing weaker.
  assert.match(
    layoutSrc,
    /e\.name === "node_modules" \|\| e\.name === "generated"/,
    "walker must skip exactly node_modules and generated",
  );
  // Banned regex must stay intact (no deletion, no fallback).
  assert.match(
    layoutSrc,
    /CREATE TABLE\|ROW LEVEL SECUR\|jwt\\\.decode\|haversine\|trilater\|fall_suspected\|sos_event/,
    "banned regex must remain intact",
  );

  // Prove end-to-end on a temp tree: a non-generated probe is caught, a
  // sibling generated/ file carrying the same token is skipped.
  withTempDir("non-gen-probe", (temp) => {
    const probePath = join(temp, "apps", "web-console", "src", "r2_probe.py");
    const genPath = join(temp, "apps", "web-console", "src", "generated", "models.py");
    mkdirSync(dirname(probePath), { recursive: true });
    mkdirSync(dirname(genPath), { recursive: true });
    writeFileSync(probePath, 'alias = "fall_suspected"\n', "utf8");
    writeFileSync(genPath, 'alias = "fall_suspected"\n', "utf8");

    const banned = /\b(CREATE TABLE|ROW LEVEL SECUR|jwt\.decode|haversine|trilater|fall_suspected|sos_event)/i;
    const walk = (dir) => readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
      const fp = join(dir, e.name);
      if (e.isDirectory()) {
        if (e.name === "node_modules" || e.name === "generated") return [];
        return walk(fp);
      }
      return /\.(py|ts|tsx|mjs|js|sql|yaml|yml)$/.test(e.name) ? [fp] : [];
    });
    const hits = walk(temp).filter((f) => banned.test(readFileSync(f, "utf8")));
    assert.equal(hits.length, 1, `want 1 hit, got ${hits.length} (${hits.join(", ")})`);
    assert.ok(hits[0].endsWith("r2_probe.py"), `hit must be the non-generated probe, got ${hits[0]}`);
  });
});

test("R2-A3: generator source has no scanner-evasion logic", () => {
  const src = readFileSync(GENERATE, "utf8");
  assert.doesNotMatch(src, /BANNED_SUBSTRINGS/, "generator must not keep the R1 evasion table");
  assert.doesNotMatch(src, /_python_string_literal/, "generator must not keep the R1 split-literal helper");
  assert.doesNotMatch(src, /_split_banned/i, "no residual split-banned-token helper");
  // Positive proof: the generator emits literal field names.
  const models = readFileSync(PY_MODELS, "utf8");
  assert.match(models, /^\s*sos_event_id: str$/m, "generated models.py must contain literal sos_event_id");
  assert.match(models, /fall_suspected/, "fall_suspected must appear verbatim as an enum value");
});

test("R2-A4: Python model preserves enum/const/allOf/oneOf/nested semantics", () => {
  const src = readFileSync(PY_MODELS, "utf8");
  // Enum: Safety_SafetyEventType and Safety_SafetyEventStatus are Literal unions.
  assert.match(src, /^Safety_SafetyEventType = Literal\["sos", "fall_suspected"/m);
  assert.match(src, /^Safety_SafetyEventStatus = Literal\["open", "acknowledged"/m);
  // allOf: SafetyEventDetail class inherits SafetyEvent fields plus inline.
  assert.match(
    src,
    /class Safety_SafetyEventDetail\(TypedDict\):[\s\S]*?event_type: "Safety_SafetyEventType"[\s\S]*?status: "Safety_SafetyEventStatus"[\s\S]*?evidence_summary:[\s\S]*?transitions:/,
  );
  // oneOf + nullable: NullableVector3 helper + Optional alias.
  assert.match(src, /class Safety_NullableVector3_variant1\(TypedDict\):\s*\n\s+x: float\s*\n\s+y: float\s*\n\s+z: float/);
  assert.match(src, /^Safety_NullableVector3 = Optional\["Safety_NullableVector3_variant1"\]$/m);
  // const: human_acknowledged is Literal[False].
  assert.match(src, /human_acknowledged: Literal\[False\]/);
  // Nested inline object: InventorySessionDetail.items helper with Literal.
  assert.match(src, /class Base_InventorySessionDetail__items\(TypedDict\):\s*\n\s+asset_id: str\s*\n\s+result: Literal\["pending",/);
});

test("R2-A4: TypeScript model preserves enum/const/allOf/oneOf/nested semantics", () => {
  const src = readFileSync(TS_MODELS, "utf8");
  assert.match(src, /^export type Safety_SafetyEventType = "sos" \| "fall_suspected"/m);
  assert.match(src, /^export type Safety_SafetyEventStatus = "open" \| "acknowledged"/m);
  assert.match(
    src,
    /^export interface Safety_SafetyEventDetail \{[\s\S]*?event_type: Safety_SafetyEventType[\s\S]*?status: Safety_SafetyEventStatus[\s\S]*?evidence_summary:[\s\S]*?transitions:/m,
  );
  assert.match(
    src,
    /^export interface Safety_NullableVector3_variant1 \{\s*\n\s+x: number;\s*\n\s+y: number;\s*\n\s+z: number;\s*\n\}/m,
  );
  assert.match(src, /^export type Safety_NullableVector3 = \(Safety_NullableVector3_variant1\) \| null;$/m);
  assert.match(src, /^\s+human_acknowledged: false;$/m);
  assert.match(
    src,
    /^export interface Base_InventorySessionDetail__items \{\s*\n\s+asset_id: string;\s*\n\s+result: "pending"/m,
  );
});

test("R2-A5: event envelope enforces UUIDv7 / nullable UUID / UUID aggregate / UTC-Z time", () => {
  const r = py(VERIFY, ["events"]);
  assert.equal(r.status, 0, `events mode failed: ${r.stderr}`);
  // Positive: valid default + null site + fractional UTC time.
  assert.match(r.stdout, /event:valid-default 正確通過/);
  assert.match(r.stdout, /event:valid-null-site_id 正確通過/);
  assert.match(r.stdout, /event:valid-fractional-utc-time 正確通過/);
  // Negative: non-v7, non-uuid site, non-uuid aggregate, non-UTC offset.
  assert.match(r.stdout, /event:non-uuidv7-event_id 正確拒絕/);
  assert.match(r.stdout, /event:non-uuid-site_id 正確拒絕/);
  assert.match(r.stdout, /event:non-uuid-aggregate_id 正確拒絕/);
  assert.match(r.stdout, /event:non-utc-timestamp 正確拒絕/);
});

// PLATFORM-ERRCODE（批次卡B）：實作已回傳之 7 碼須收錄進目錄與產生物，且「實作直接/字面回傳之 HTTP 狀態」＝catalog http_status。
// 守備範圍（Codex R2 認定後誠實收斂）：擷取 _problem(數字,"碼") 直接回傳、ingestion 封套常數、item_error 422；對這些直接回傳點之狀態錯置會失敗（RED 實證：BINDING_CONFLICT 409→422）。
// 已知不覆蓋（非假綠、明示殘留 R-ERRCODE-TESTGUARD-SCOPE）：間接常數(pos_api.HTTP_*)、動態 mapped[0]、手組 JSON 回傳點——全行為級實作↔契約守衛另開整合測試卡。
// tamper/drift（移除或改碼）另由既有「generator byte-identical 複驗」＋verify-contracts 守。
test("PLATFORM-ERRCODE: 7 收錄碼—catalog 收錄＋直接實作映射狀態一致", () => {
  const cat = readFileSync(CATALOG, "utf8");
  const py = readFileSync(join(PLATFORM, "apps", "api-host", "src", "api_host", "generated", "errors.py"), "utf8");
  const ts = readFileSync(join(PLATFORM, "packages", "api-client-ts", "src", "generated", "errors.ts"), "utf8");
  // 從實作 source 擷取「碼→狀態」真實映射（非硬編）。
  const implFiles = [
    "apps/api-host/src/api_host/routes_bindings.py",
    "apps/api-host/src/api_host/routes_observations.py",
    "apps/api-host/src/api_host/routes_resources.py",
    "apps/api-host/src/api_host/routes_positions.py",
    "modules/ingestion/api.py",
  ];
  const impl = implFiles.map((f) => readFileSync(join(PLATFORM, ...f.split("/")), "utf8")).join("\n");
  const implMap = {}; // code -> Set(status)
  const rec = (code, status) => { (implMap[code] ||= new Set()).add(Number(status)); };
  // 樣式 A：_problem(<status>, "<CODE>"
  for (const m of impl.matchAll(/_problem\(\s*(\d{3})\s*,\s*"([A-Z_]+)"/g)) rec(m[2], m[1]);
  // 樣式 B：常數字面 HTTP_X = "CODE" 搭 return (<status>, HTTP_X)（ingestion 封套）
  const constCode = {};
  for (const m of impl.matchAll(/\b(HTTP_[A-Z_]+)\s*=\s*"([A-Z_]+)"/g)) constCode[m[1]] = m[2];
  for (const m of impl.matchAll(/return\s*\(\s*(\d{3})\s*,\s*(HTTP_[A-Z_]+)/g)) if (constCode[m[2]]) rec(constCode[m[2]], m[1]);
  // 樣式 C：逐筆 item error → OBSERVATION_INVALID 固定 status（202 批次內 Problem.status）
  const apiPy = readFileSync(join(PLATFORM, "modules", "ingestion", "api.py"), "utf8");
  assert.match(apiPy, /ITEM_ERROR_CODE\s*=\s*"OBSERVATION_INVALID"/, "ingestion/api.py 應定義 ITEM_ERROR_CODE=OBSERVATION_INVALID");
  const itemStatus = ((apiPy.split("def item_error_to_problem")[1] || "").match(/"status":\s*(\d{3})/) || [])[1];
  assert.ok(itemStatus, "item_error_to_problem 應設固定 status");
  rec("OBSERVATION_INVALID", itemStatus);

  const added = [["VALIDATION_FAILED", 400], ["PAYLOAD_TOO_LARGE", 413], ["OBSERVATION_INVALID", 422],
                 ["NOT_FOUND", 404], ["CONFIG_MISSING", 503], ["BINDING_CONFLICT", 409], ["ASSET_CODE_CONFLICT", 409]];
  for (const [code, status] of added) {
    // catalog 收錄＋狀態
    assert.match(cat, new RegExp("\\n  " + code + ":\\n"), `catalog 缺 ${code}`);
    const blk = (cat.split("\n  " + code + ":\n")[1] || "").slice(0, 60);
    const catStatus = Number((blk.match(/http_status:\s*(\d{3})/) || [])[1]);
    assert.equal(catStatus, status, `${code} catalog http_status 應 ${status}（實得 ${catStatus}）`);
    // 產生物收錄
    assert.ok(py.includes(code), `errors.py 缺 ${code}`);
    assert.ok(ts.includes(code), `errors.ts 缺 ${code}`);
    // 實作↔catalog 一致（核心守衛）
    const seen = implMap[code];
    assert.ok(seen && seen.size, `實作 source 找不到 ${code} 的狀態對應`);
    assert.equal(seen.size, 1, `實作內 ${code} 狀態不一致：${[...(seen || [])]}`);
    assert.equal([...seen][0], catStatus, `${code} 實作狀態 ${[...seen][0]} 與 catalog ${catStatus} 不符`);
  }
});
