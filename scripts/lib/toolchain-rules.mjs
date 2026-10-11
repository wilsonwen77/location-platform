// 工具鏈判準的純邏輯。沒有 I/O、沒有子行程，所以測試可以直接呼叫，
// 不需要任何「可替換證據來源」的 CLI 旗標（舊版的 --probe 就是靠那個開後門）。
//
// 設計重點（Codex 窄化複驗 C1 的根治）：
//   必要工具清單寫在這裡，不從鎖檔讀。鎖檔只能宣告「每個工具要求什麼版本」，
//   不能決定「要檢查哪些工具」。所以把鎖檔的 tools 清空不會讓檢查變寬，
//   反而會因為缺項而紅燈。

// 這份清單是權威。鎖檔少任何一項就是不合法。
export const REQUIRED_TOOLS = Object.freeze([
  "node", "pnpm", "python", "uv", "git",
  "docker", "dockerCompose", "java", "androidSdk", "postgresql", "postgis",
]);

export const CODES = Object.freeze({
  DRIFT: "TOOLCHAIN-E-DRIFT-001",
  MISSING: "TOOLCHAIN-E-MISSING-001",
  LOCK: "TOOLCHAIN-E-LOCK-001",
});

// 單段：禁止前導零、最多 9 位數。直接用 regex 字面值，不用字串拼接——
// 字串拼接的反斜線在這台機器的 shell heredoc 會被吃掉一層（今天已踩三次）。
// 單段：禁止前導零、最多 9 位數。
// 刻意不使用反斜線（用 [0-9] 代替 d-class、[.] 代替跳脫點）：
// 這台機器的 shell heredoc 會吃掉一層反斜線，今天已經踩三次（Windows 路徑、兩次 regex）。
const EXACT = /^(?:0|[1-9][0-9]{0,8})[.](?:0|[1-9][0-9]{0,8})(?:[.](?:0|[1-9][0-9]{0,8}))?$/;
const MINOR = /^(?:0|[1-9][0-9]{0,8})[.](?:0|[1-9][0-9]{0,8})[.]x$/;

// required 只有三種合法寫法。其他（空值、*、>=、^、latest、24.x、四段、前導零）全部不合法。
export function requiredKind(req) {
  if (req === "present") return "present";
  if (typeof req !== "string") return "invalid";
  if (EXACT.test(req)) return "exact";
  if (MINOR.test(req)) return "minor";
  return "invalid";
}

export function satisfies(req, observed) {
  if (typeof observed !== "string" || observed === "") return false;
  const kind = requiredKind(req);
  if (kind === "present") return true;
  if (kind === "exact") return observed === req;
  if (kind === "minor") return observed.startsWith(req.slice(0, -1));
  return false;
}

// 鎖檔結構驗證。回傳錯誤訊息陣列（空陣列代表合法）。
export function validateLock(lock) {
  const errors = [];
  if (!lock || typeof lock !== "object" || Array.isArray(lock)) {
    return ["鎖檔不是物件"];
  }
  if (lock.schemaVersion !== "loc-toolchain-lock.v1") {
    errors.push(`schemaVersion 必須是 loc-toolchain-lock.v1，實際是 ${JSON.stringify(lock.schemaVersion)}`);
  }
  const tools = lock.tools;
  if (!tools || typeof tools !== "object" || Array.isArray(tools)) {
    errors.push("tools 必須是物件");
    return errors;
  }
  // 覆蓋率：程式碼端的必要清單是權威，鎖檔少一項就紅。
  for (const name of REQUIRED_TOOLS) {
    if (!Object.prototype.hasOwnProperty.call(tools, name)) {
      errors.push(`鎖檔缺少必要工具: ${name}`);
      continue;
    }
    const spec = tools[name];
    if (!spec || typeof spec !== "object" || Array.isArray(spec)) {
      errors.push(`${name} 的項目不是物件`);
      continue;
    }
    if (requiredKind(spec.required) === "invalid") {
      errors.push(`${name}: required=${JSON.stringify(spec.required)} 不是精確版（兩或三段、無前導零）、major.minor.x 或 present`);
    }
    if (!Object.prototype.hasOwnProperty.call(spec, "observed")) {
      errors.push(`${name} 缺 observed`);
    }
    if (typeof spec.measuredAt !== "string" || spec.measuredAt === "") {
      errors.push(`${name} 缺 measuredAt`);
    }
  }
  // 多出來的工具不是錯，但要提醒不得用它取代必要項
  return errors;
}

// 用「程式碼端必要清單」逐項比對實測值。measurements 是 {toolName: versionString|null}。
export function evaluate(lock, measurements) {
  const lockErrors = validateLock(lock);
  const rows = [];
  const drifts = [];
  const missing = [];
  if (lockErrors.length) return { lockErrors, rows, drifts, missing };

  for (const name of REQUIRED_TOOLS) {
    const required = lock.tools[name].required;
    const observed = Object.prototype.hasOwnProperty.call(measurements, name) ? measurements[name] : null;
    const ok = satisfies(required, observed);
    rows.push({ name, required, observed: observed ?? "(not found)", ok });
    if (ok) continue;
    if (observed === null || observed === undefined || observed === "") {
      missing.push(`${name}: required=${required} 但本機找不到`);
    } else {
      drifts.push(`${name}: required=${required} observed=${observed}`);
    }
  }
  return { lockErrors, rows, drifts, missing };
}
