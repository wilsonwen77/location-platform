#!/usr/bin/env node
// 依賴關卡（Codex 窄化複驗後重寫）。真實入口、誠實擋下。
//
// 修掉的問題：
//   J4 只驗 psql 用戶端主版，沒查伺服器版本 -> 現在查 server_version 與 PostGIS extversion。
//   J5 Windows 的 cmd.exe 不展開 $DATABASE_URL，連線測試永遠假失敗
//      -> 現在把連線字串當 argv 元素傳給 psql，不經任何 shell 變數展開。
//   J6 Android SDK 只看三個目錄存在，空目錄即可冒充
//      -> 現在驗 adb 與 sdkmanager 執行檔、build-tools 非空、platforms 有 android-34 以上。
//   C2 一律不使用 shell:true，全部 argv 陣列。
//
// 嚴禁改成永遠回傳 0 的假成功腳本，也嚴禁加入可跳過檢查的旗標。
import { existsSync, readdirSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { join } from "node:path";

const WIN = process.platform === "win32";

// 執行 argv，不經 shell。回傳 {ok, out}；跑不起來或非零都是 ok:false。
function runArgv(argv, timeout = 30000) {
  const [exe, ...args] = argv;
  const opts = { encoding: "utf8", timeout, shell: false, windowsHide: true };
  let r = spawnSync(exe, args, opts);
  if (r.error && r.error.code === "ENOENT" && WIN) {
    const comspec = process.env.COMSPEC || "cmd.exe";
    r = spawnSync(comspec, ["/d", "/s", "/c", exe, ...args], opts);
  }
  if (r.error) return { ok: false, out: String(r.error.code || r.error.message) };
  const out = `${r.stdout ?? ""}${r.stderr ?? ""}`;
  return { ok: r.status === 0, out };
}

function hasExe(dir, base) {
  return existsSync(join(dir, base)) || existsSync(join(dir, `${base}.exe`))
    || existsSync(join(dir, `${base}.bat`)) || existsSync(join(dir, `${base}.cmd`));
}

function dirEntries(dir) {
  try { return readdirSync(dir, { withFileTypes: true }).filter((e) => e.isDirectory()).map((e) => e.name); }
  catch { return []; }
}

const GATES = {
  android: {
    code: "BLOCKED_DEPENDENCY-ANDROID-001",
    why: "Android development build 需要 JDK 17+ 與內容完整的 Android SDK",
    fix: "安裝 JDK 17+ 與 Android SDK（platform-tools 含 adb、cmdline-tools 含 sdkmanager、build-tools、platform 34 以上）並把 ANDROID_HOME 指向 SDK 根目錄。屬系統級安裝，需 Wilson 明確授權。",
    owner: "PLATFORM-T10",
    check() {
      const miss = [];
      const java = runArgv(["java", "--version"]);
      if (!java.ok) miss.push("java 不在 PATH 或無法執行");
      else {
        const m = java.out.match(/^[A-Za-z]+[ ]+([0-9]+)/m);
        const major = m ? Number(m[1]) : 0;
        if (major < 17) miss.push(`JDK 主版 ${major || "無法判讀"} 低於要求的 17`);
      }
      const sdk = process.env.ANDROID_HOME || process.env.ANDROID_SDK_ROOT;
      if (!sdk) { miss.push("ANDROID_HOME / ANDROID_SDK_ROOT 皆未設定"); return miss; }
      if (!existsSync(sdk)) { miss.push(`SDK 路徑不存在: ${sdk}`); return miss; }
      // 不只看目錄在不在，要看裡面真的有東西（空目錄不得冒充）
      if (!hasExe(join(sdk, "platform-tools"), "adb")) miss.push("platform-tools 內找不到 adb 執行檔");
      if (!hasExe(join(sdk, "cmdline-tools", "latest", "bin"), "sdkmanager")
          && !hasExe(join(sdk, "tools", "bin"), "sdkmanager")) miss.push("找不到 sdkmanager 執行檔");
      const builds = dirEntries(join(sdk, "build-tools"));
      if (builds.length === 0) miss.push("build-tools 內沒有任何版本");
      const platforms = dirEntries(join(sdk, "platforms"));
      const apis = platforms.map((p) => Number((p.match(/^android-([0-9]+)$/) ?? [])[1] ?? 0));
      if (!apis.some((n) => n >= 34)) miss.push(`platforms 內沒有 android-34 以上（實際: ${platforms.join(", ") || "空"}）`);
      return miss;
    },
  },
  database: {
    code: "BLOCKED_DEPENDENCY-POSTGRES-001",
    why: "資料庫遷移與 RLS 驗收需要可連線的 PostgreSQL 18.x 伺服器搭配 PostGIS 3.6.4（docs/decisions/0003-postgis-image-pin.md）",
    fix: "以 infra/compose 啟動固定 digest 的 PostGIS 容器，並設定 DATABASE_URL，或（Windows 無 host psql 時）設定 LOC_DB_CONTAINER 指向已啟動且 digest 吻合的容器。安裝 host PostgreSQL 屬系統級安裝，需 Wilson 明確授權。",
    owner: "PLATFORM-T03",
    check() {
      // 執行用映像由 docs/decisions/0003-postgis-image-pin.md 固定；僅完整 digest 可作執行依據。
      // Codex R1 Major：舊 host-psql 路徑完全不檢查 digest、且只比對主版 18（18.1 也放行）。
      // 修正：一律強制「digest 吻合的固定映像容器」，並精確比對 PostgreSQL 18.6（含 minor）。
      const PINNED_DIGEST = "sha256:60f6ad1d21ea86a67d47780b9a0d1e1d200500f62b19293fa834d0dea80b8677";

      // 精確版本判準：PostgreSQL 必須 18.6（major.minor 皆符），PostGIS 必須 3.6.4。
      const judge = (serverVer, gisVer) => {
        const out = [];
        const sm = String(serverVer).trim().match(/^([0-9]+)[.]([0-9]+)/);
        const major = sm ? Number(sm[1]) : 0;
        const minor = sm ? Number(sm[2]) : -1;
        if (major !== 18 || minor !== 6) {
          out.push(`PostgreSQL 伺服器版本 ${String(serverVer).trim() || "無法判讀"} 與要求的精確 18.6 不符`);
        }
        const ver = String(gisVer).trim();
        if (!ver) out.push("伺服器未安裝 postgis 擴充");
        else if (ver !== "3.6.4") out.push(`PostGIS ${ver} 與 docs/decisions/0003 要求的 3.6.4 不符`);
        return out;
      };

      // 不論 host 有無 psql，執行依據一律是「digest 吻合的固定映像容器」——沒有繞過路徑。
      const container = process.env.LOC_DB_CONTAINER;
      if (!container) {
        return ["未設定 LOC_DB_CONTAINER 指向已啟動且 digest 吻合的固定映像容器；本任務的 DB 驗收只認固定 digest 容器，無繞過路徑"];
      }
      const running = runArgv(["docker", "inspect", "-f", "{{.State.Running}}", container]);
      if (!running.ok || running.out.trim() !== "true") {
        return [`LOC_DB_CONTAINER=${container} 不存在或未在執行`];
      }
      // 以 RepoDigests 驗證容器映像為固定 digest，杜絕「任何 postgres 容器都算過」。
      const imgId = runArgv(["docker", "inspect", "-f", "{{.Image}}", container]);
      if (!imgId.ok) { return [`無法取得 ${container} 的映像 ID`]; }
      const repo = runArgv(["docker", "image", "inspect", "-f", "{{json .RepoDigests}}", imgId.out.trim()]);
      if (!repo.ok || !repo.out.includes(PINNED_DIGEST)) {
        return [`${container} 的映像 RepoDigests 不含固定 digest ${PINNED_DIGEST}（實際: ${repo.out.trim()}）`];
      }
      const user = process.env.POSTGRES_USER || "postgres";
      const db = process.env.POSTGRES_DB || process.env.POSTGRES_USER || "postgres";
      const srv = runArgv(["docker", "exec", container, "psql", "-U", user, "-d", db, "-tAc", "show server_version"]);
      if (!srv.ok) { return [`容器內連線失敗: ${srv.out.trim().split("\n")[0] ?? ""}`]; }
      const gis = runArgv(["docker", "exec", container, "psql", "-U", user, "-d", db, "-tAc", "select extversion from pg_extension where extname = 'postgis'"]);
      return judge(srv.out, gis.ok ? gis.out : "");
    },
  },
  contract: {
    code: "BLOCKED_UPSTREAM-CONTRACT-001",
    why: "契約測試的 OpenAPI 與 JSON Schema 由 PLATFORM-T02 建立，本輪禁止提前施工",
    fix: "等 Codex 下發 PLATFORM-T02 任務卡；該卡完成時必須把本入口換成真正的契約測試命令，不可只留這個 blocker。",
    owner: "PLATFORM-T02",
    check() {
      const dir = join(process.cwd(), "packages", "contracts", "openapi");
      if (existsSync(dir)) {
        return ["上游契約目錄已存在，本 blocker 必須被真正的契約測試取代（PLATFORM-T02 的責任）"];
      }
      return ["PLATFORM-T02 尚未施工，無契約可測"];
    },
  },
  e2e: {
    code: "BLOCKED_UPSTREAM-E2E-001",
    why: "端到端測試需要 PLATFORM-T04 到 PLATFORM-T11 的實際功能",
    fix: "等後續任務卡；PLATFORM-T16 必須把本入口換成真正的端到端測試命令。",
    owner: "PLATFORM-T16",
    check: () => ["上游功能尚未施工，無端到端流程可跑"],
  },
};

const name = process.argv[2];
const gate = GATES[name];
if (!gate) {
  console.error(`未知依賴關卡: ${name}；可用: ${Object.keys(GATES).join(", ")}`);
  process.exit(2);
}

const missing = gate.check();
if (missing.length === 0) {
  console.log(`DEPENDENCY-OK ${name}: 依賴齊備（版本、內容與連線皆已實測）`);
  process.exit(0);
}

console.error(`${gate.code} ${gate.why}`);
for (const m of missing) console.error(`  - ${m}`);
console.error(`  修復方式: ${gate.fix}`);
console.error(`  負責任務卡: ${gate.owner}`);
process.exit(1);
