import assert from "node:assert/strict";
import test from "node:test";

import {
  classifyDevLoginProbe,
  shouldRenderDevLoginPanel,
} from "../src/shell/devLoginModel.ts";

test("後端以 JSON 404 表示 dev-login 關閉，面板應隱藏", () => {
  const result = classifyDevLoginProbe(404, "application/json; charset=utf-8");
  assert.equal(result, "disabled");
  assert.equal(shouldRenderDevLoginPanel(result), false);
});

test("Vite 或代理伺服器回 HTML 404 時，不可誤判成旗標關閉", () => {
  const result = classifyDevLoginProbe(404, "text/html");
  assert.equal(result, "error");
  assert.equal(shouldRenderDevLoginPanel(result), true);
});

test("成功的 JSON 回應可顯示示範帳號", () => {
  const result = classifyDevLoginProbe(200, "application/json");
  assert.equal(result, "ready");
  assert.equal(shouldRenderDevLoginPanel(result), true);
});
