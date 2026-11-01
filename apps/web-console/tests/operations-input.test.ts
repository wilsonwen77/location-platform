import test from "node:test";
import assert from "node:assert/strict";
import { parseAssetPairs, parseHandoverItems } from "../src/operations/input.ts";
test("資產與交接輸入會先驗證格式", () => {
  assert.deepEqual(parseAssetPairs("a,z\nb,z"), [["a", "z"], ["b", "z"]]);
  assert.throws(() => parseAssetPairs("a,z\na,z"), /不可重複/);
  assert.deepEqual(parseHandoverItems('[{"asset_id":"a"}]'), [{ asset_id: "a" }]);
  assert.throws(() => parseHandoverItems("bad"));
});
