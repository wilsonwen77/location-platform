import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

test("測試部署 compose 固定映像摘要並只開本機埠", () => {
  const text = readFileSync(new URL("../infra/compose/test.yml", import.meta.url), "utf8");
  assert.match(text, /image:\s+alpine@sha256:[a-f0-9]{64}/);
  assert.match(text, /image:\s+postgis\/postgis@sha256:[a-f0-9]{64}/);
  assert.match(text, /127\.0\.0\.1:\$\{LOC_DB_PORT/);
});
