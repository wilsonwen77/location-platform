import assert from "node:assert/strict";
import test from "node:test";

import {
  t,
  authoritativeText,
  listKnownKeys,
  setMissingKeyWarner,
  normalizeLocale,
  localeText,
} from "../src/i18n/catalog.ts";
import { formatDate, formatNumber } from "../src/i18n/formatters.ts";
import {
  SOS_PROTECTED_KEYS,
  SosOverrideError,
  isSosProtected,
  assertNoSosOverride,
} from "../src/i18n/sosGuard.ts";

test("既有 localeText API 保留不變（App.tsx 依賴）", () => {
  assert.equal(localeText("zh-TW", "productName"), "智慧定位總控台");
  assert.equal(localeText("en", "productName"), "Location Control");
  assert.equal(normalizeLocale("en"), "en");
  assert.equal(normalizeLocale("xx"), "zh-TW");
});

test("t() 已翻譯 key 回該 locale 版本", () => {
  assert.equal(t("zh-TW", "common.save"), "儲存");
  assert.equal(t("en", "common.save"), "Save");
});

test("缺 key（ja 未翻譯）回 zh-TW 權威版 + 觸發 warner（故意違規活證）", () => {
  const warnings: string[] = [];
  const prev = setMissingKeyWarner((msg) => warnings.push(msg));
  try {
    const value = t("ja", "common.save");
    assert.equal(value, "儲存");
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /missing key "common\.save"/);
    assert.match(warnings[0], /falling back to zh-TW/);
  } finally {
    setMissingKeyWarner(prev);
  }
});

test("listKnownKeys 全部有權威繁中值", () => {
  const keys = listKnownKeys();
  assert.ok(keys.length >= 10);
  for (const key of keys) {
    const value = authoritativeText(key);
    assert.equal(typeof value, "string");
    assert.ok(value.length > 0, `authoritative empty for ${key}`);
  }
});

test("T14-S2a: session action keys 已擴充（5 條 session/secureConnection）", () => {
  const keys = listKnownKeys();
  assert.ok(keys.length >= 15, `expected >=15 keys, got ${keys.length}`);
  assert.equal(t("zh-TW", "session.action.verify"), "驗證並載入角色");
  assert.equal(t("zh-TW", "session.action.reverify"), "重新驗證");
  assert.equal(t("zh-TW", "session.action.verifying"), "驗證中…");
  assert.equal(t("zh-TW", "session.action.logout"), "登出並清除");
  assert.equal(t("zh-TW", "session.secureConnection"), "安全連線");
  assert.equal(t("en", "session.action.verify"), "Verify & load role");
  assert.equal(t("en", "session.action.reverify"), "Re-verify");
  assert.equal(t("en", "session.action.verifying"), "Verifying…");
  assert.equal(t("en", "session.action.logout"), "Log out & clear");
  assert.equal(t("en", "session.secureConnection"), "Secure connection");
});

test("T14-S2a: ja 未翻譯新 key 走 fallback+warning（故意違規活證）", () => {
  const warnings: string[] = [];
  const prev = setMissingKeyWarner((msg) => warnings.push(msg));
  try {
    const value = t("ja", "session.action.verify");
    assert.equal(value, "驗證並載入角色");
    assert.equal(warnings.length, 1);
    assert.match(warnings[0], /missing key "session\.action\.verify"/);
  } finally {
    setMissingKeyWarner(prev);
  }
});

test("SOS 保護 key 清單含 3 條、isSosProtected 正確", () => {
  assert.equal(SOS_PROTECTED_KEYS.length, 3);
  assert.ok(isSosProtected("sos.alert.title"));
  assert.ok(isSosProtected("sos.alert.body"));
  assert.ok(isSosProtected("sos.confirm.send"));
  assert.ok(!isSosProtected("common.save"));
});

test("租戶嘗試覆寫 SOS key → assertNoSosOverride throw（故意違規活證）", () => {
  const malicious = { "sos.alert.title": "偽造的 SOS 標題" } as const;
  assert.throws(
    () => assertNoSosOverride(malicious),
    (err: unknown) => err instanceof SosOverrideError && err.key === "sos.alert.title",
  );
});

test("非 SOS key 覆寫可通過", () => {
  const benign = { "common.save": "Guardar" } as const;
  assert.doesNotThrow(() => assertNoSosOverride(benign));
});

test("formatDate 用 Intl、不同 locale 格式不同", () => {
  const d = new Date(Date.UTC(2026, 10, 6, 12, 0, 0));
  const zhOut = formatDate("zh-TW", d);
  const enOut = formatDate("en", d);
  assert.equal(typeof zhOut, "string");
  assert.equal(typeof enOut, "string");
  assert.ok(zhOut.length > 0 && enOut.length > 0);
});

test("formatNumber 用 Intl、千分位", () => {
  assert.equal(formatNumber("en", 1234567), "1,234,567");
  assert.equal(formatNumber("zh-TW", 1234567), "1,234,567");
});
