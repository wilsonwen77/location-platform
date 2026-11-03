import fs from "node:fs/promises";
import path from "node:path";
import process from "node:process";

const root = process.cwd();
const manifestArg = process.argv.indexOf("--manifest");
const manifestPath = manifestArg >= 0
  ? path.resolve(root, process.argv[manifestArg + 1])
  : path.join(root, "data", "government-scene-sources", "taipei101.sources.json");
const outArg = process.argv.indexOf("--out");
const outPath = outArg >= 0 ? path.resolve(root, process.argv[outArg + 1]) : null;
const manifest = JSON.parse(await fs.readFile(manifestPath, "utf8"));

const checks = await Promise.all(manifest.sources.map(async (source) => {
  if (source.mode === "authorization-required") {
    return { id: source.id, mode: source.mode, status: "pending", httpStatus: null, note: "需要場館授權，未自動抓取室內模型" };
  }
  try {
    const response = await fetch(source.url, { method: "GET", redirect: "follow", signal: AbortSignal.timeout(20_000) });
    return { id: source.id, mode: source.mode, status: response.status === source.expectedHttpStatus ? "reachable" : "unexpected-status", httpStatus: response.status, finalUrl: response.url };
  } catch (error) {
    const causeCode = error?.cause?.code;
    if (causeCode === "UNABLE_TO_VERIFY_LEAF_SIGNATURE" || causeCode === "CERT_HAS_EXPIRED") {
      return {
        id: source.id,
        mode: source.mode,
        status: "tls-unverified",
        httpStatus: null,
        error: String(error?.message ?? error),
        note: "來源可能可連線，但目前執行環境無法完成 TLS 憑證驗證；不得視為已通過"
      };
    }
    return { id: source.id, mode: source.mode, status: "unreachable", httpStatus: null, error: String(error?.message ?? error) };
  }
}));

const report = {
  schemaVersion: "government-scene-source-check.v1",
  sceneId: manifest.sceneId,
  checkedAt: new Date().toISOString(),
  cadence: manifest.checkCadence,
  promoteAutomatically: manifest.policy.promoteAutomatically,
  checks,
};

console.log(JSON.stringify(report, null, 2));
if (outPath) await fs.writeFile(outPath, `${JSON.stringify(report, null, 2)}\n`, "utf8");
process.exitCode = checks.some((check) => ["unreachable", "unexpected-status", "tls-unverified"].includes(check.status)) ? 21 : 0;
