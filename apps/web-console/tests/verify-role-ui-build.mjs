import { spawnSync } from "node:child_process";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const packageRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const command = process.platform === "win32" ? "cmd.exe" : "pnpm";
const args = process.platform === "win32"
  ? ["/d", "/s", "/c", "pnpm run build"]
  : ["run", "build"];
const result = spawnSync(command, args, {
  cwd: packageRoot,
  encoding: "utf8",
  env: { ...process.env, CI: "1" },
});

process.stdout.write(result.stdout ?? "");
process.stderr.write(result.stderr ?? "");
if (result.error) {
  console.error(`ROLE_UI_BUILD_DEPENDENCY_ERROR: ${result.error.message}`);
  process.exit(71);
}
process.exit(result.status ?? 72);
