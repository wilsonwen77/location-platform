import test from "node:test";
import assert from "node:assert/strict";
import { sceneSwitcherView } from "../src/scenes/selection.ts";

test("場景切換器列出六個場景並保留目前選擇", () => {
  const view = sceneSwitcherView("hospital");
  assert.equal(view.options.length, 6);
  assert.equal(view.selected.active, "hospital");
});
