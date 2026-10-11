#!/usr/bin/env node
// PLATFORM-T01 工具鏈漂移檢查（Codex 窄化複驗後重寫）。
//
// 三條硬規則（Wilson 2026-10-09 批准）：
//   1. 不使用 shell:true。全部 argv 陣列直接 spawn，不拼字串。
//      解掉 C2：舊版把鎖檔的 probe 用 join(" ") 加 shell 執行，改鎖檔就能跑任意指令。
//   2. 不提供任何「可替換證據來源」的旗標。舊版的 --probe 可以用 fixture
//      完全取代實機量測（C1 的第二層）。現在只剩 --lock，而鎖檔只能宣告
//      「要求什麼版本」，不能決定「檢查哪些工具」或「用什麼指令量測」。
//   3. 判準與必要工具清單放在 scripts/lib/toolchain-rules.mjs，可被測試直接呼叫，
//      所以測試不需要走正式 CLI，也就不需要後門。
//
// 退出碼：相符 0；版本漂移 TOOLCHAIN-E-DRIFT-001；工具缺失 TOOLCHAIN-E-MISSING-001；
//         鎖檔被放寬或缺項 TOOLCHAIN-E-LOCK-001。全部非零。
import { readFileSync } from "node:fs";
import { existsSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";
import { CODES, REQUIRED_TOOLS, evaluate } from "./lib/toolchain-rules.mjs";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");

function arg(name, fallback) {
  const i = process.argv.indexOf(`--${name}`);
  return i === -1 ? fallback : process.argv[i + 1];
}
const lockPath = arg("lock", join(ROOT, "toolchain.lock.json"));

// 量測指令與版本樣式都寫在這裡，不從鎖檔讀。
// 版本樣式一律錨在標籤上，不是「抓輸出第一組數字」（Codex J3）。
const PROBES = {
  node:          { argv: ["node", "--version"],              pattern: /^v?([0-9]+[.][0-9]+[.][0-9]+)/m },
  pnpm:          { argv: ["pnpm", "--version"],              pattern: /^([0-9]+[.][0-9]+[.][0-9]+)/m },
  python:        { argv: ["python", "--version"],            pattern: /Python[ ]+([0-9]+[.][0-9]+[.][0-9]+)/ },
  uv:            { argv: ["uv", "--version"],                pattern: /^uv[ ]+([0-9]+[.][0-9]+[.][0-9]+)/m },
  git:           { argv: ["git", "--version"],               pattern: /git version[ ]+([0-9]+[.][0-9]+[.][0-9]+)/ },
  docker:        { argv: ["docker", "--version"],            pattern: /Docker version[ ]+([0-9]+[.][0-9]+[.][0-9]+)/ },
  dockerCompose: { argv: ["docker", "compose", "version"],   pattern: /version[ ]+v?([0-9]+[.][0-9]+[.][0-9]+)/ },
  java:          { argv: ["java", "--version"],              pattern: /^[A-Za-z]+[ ]+([0-9]+(?:[.][0-9]+){1,2})/m },
  postgresql:    { argv: ["psql", "--version"],              pattern: /PostgreSQL[)]?[ ]+([0-9]+[.][0-9]+)/ },
  // androidSdk 沒有單一版本指令：以 SDK 根目錄與 sdkmanager 是否存在來判定。
  androidSdk:    { kind: "android-sdk" },
  // postgis 需要執行中的伺服器才能量測，本機沒有即視為缺失。
  postgis:       { kind: "needs-server" },
};

// 執行 argv，不經 shell。Windows 的 .cmd / .bat 不能直接 spawn，
// 必須交給 cmd.exe，但仍然是 argv 陣列，沒有任何字串拼接。
function runArgv(argv) {
  const [exe, ...args] = argv;
  const opts = { encoding: "utf8", timeout: 30000, shell: false, windowsHide: true };
  let r = spawnSync(exe, args, opts);
  if (r.error && r.error.code === "ENOENT" && process.platform === "win32") {
    const comspec = process.env.COMSPEC || "cmd.exe";
    r = spawnSync(comspec, ["/d", "/s", "/c", exe, ...args], opts);
  }
  if (r.error) return null;
  if (typeof r.status === "number" && r.status !== 0) return null;
  return `${r.stdout ?? ""}${r.stderr ?? ""}`;
}

function measureAndroidSdk() {
  const sdk = process.env.ANDROID_HOME || process.env.ANDROID_SDK_ROOT;
  if (!sdk || !existsSync(sdk)) return null;
  for (const sub of ["platform-tools", "build-tools", "platforms"]) {
    if (!existsSync(join(sdk, sub))) return null;
  }
  return "present";
}

function measure(name) {
  const spec = PROBES[name];
  if (!spec) return null;
  if (spec.kind === "needs-server") return null;
  if (spec.kind === "android-sdk") return measureAndroidSdk();
  const out = runArgv(spec.argv);
  if (out === null) return null;
  const m = out.match(spec.pattern);
  return m ? m[1] : null;
}

let lock;
try {
  lock = JSON.parse(readFileSync(lockPath, "utf8"));
} catch {
  console.error(`${CODES.LOCK} 讀不到或解析不了鎖檔: ${lockPath}`);
  process.exit(1);
}

const measurements = {};
for (const name of REQUIRED_TOOLS) measurements[name] = measure(name);

const { lockErrors, rows, drifts, missing } = evaluate(lock, measurements);

console.log(`probeSource=live lock=${lockPath}`);
for (const r of rows) console.log(`  ${r.ok ? "ok  " : "FAIL"} ${r.name} required=${r.required} observed=${r.observed}`);

if (lockErrors.length) {
  console.error(`${CODES.LOCK} 鎖檔不合法（判準被放寬、缺項或結構錯誤）:`);
  for (const m of lockErrors) console.error(`  - ${m}`);
  process.exit(1);
}
if (missing.length) {
  console.error(`${CODES.MISSING} 必要工具缺失（BLOCKED_DEPENDENCY，系統級安裝需 Wilson 授權）:`);
  for (const m of missing) console.error(`  - ${m}`);
  if (drifts.length) {
    console.error(`${CODES.DRIFT} 同時存在版本漂移:`);
    for (const m of drifts) console.error(`  - ${m}`);
  }
  process.exit(1);
}
if (drifts.length) {
  console.error(`${CODES.DRIFT} 實際 runtime 與藍圖要求不符:`);
  for (const m of drifts) console.error(`  - ${m}`);
  process.exit(1);
}

console.log("TOOLCHAIN-OK 全部必要工具符合藍圖要求");
process.exit(0);
