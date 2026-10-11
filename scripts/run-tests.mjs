#!/usr/bin/env node
// 測試入口。存在的理由：全域 final gate 的 G2 安全閘要求 MT 的 command 是
// 「解譯器 + repo 內實際存在的檔案」，不接受 node --test 這種純旗標形式，
// 也不接受 -e / -c 這類 inline code。所以把測試啟動收進這個檔。
import { spawnSync } from "node:child_process";

const files = [
  "tests/toolchain/layout.test.mjs",
  "tests/toolchain/toolchain.test.mjs",
];

const r = spawnSync(process.execPath, ["--test", "--test-reporter=tap", ...files], {
  stdio: "inherit",
  cwd: new URL("../", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"),
});

process.exit(r.status ?? 1);
