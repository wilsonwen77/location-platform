export const supportedLocales = ["zh-TW", "en", "ja", "th", "ko"] as const;
export type Locale = typeof supportedLocales[number];

const labels: Record<Locale, { name: string; language: string }> = {
  "zh-TW": { name: "繁體中文", language: "語言" },
  en: { name: "English", language: "Language" },
  ja: { name: "日本語", language: "言語" },
  th: { name: "ไทย", language: "ภาษา" },
  ko: { name: "한국어", language: "언어" },
};

export function normalizeLocale(value: unknown): Locale {
  return typeof value === "string" && supportedLocales.includes(value as Locale) ? value as Locale : "zh-TW";
}

export function localeLabel(locale: Locale): string { return labels[locale].name; }
export function localeLanguageLabel(locale: Locale): string { return labels[locale].language; }

export function localeText(locale: Locale, key: "productName" | "languageChanged"): string {
  const text: Record<Locale, Record<"productName" | "languageChanged", string>> = {
    "zh-TW": { productName: "智慧定位總控台", languageChanged: "語言已切換" },
    en: { productName: "Location Control", languageChanged: "Language changed" },
    ja: { productName: "スマート位置情報コンソール", languageChanged: "言語を変更しました" },
    th: { productName: "คอนโซลควบคุมตำแหน่งอัจฉริยะ", languageChanged: "เปลี่ยนภาษาแล้ว" },
    ko: { productName: "스마트 위치 통합 관제", languageChanged: "언어가 변경되었습니다" },
  };
  return text[locale][key];
}

export type CommonKey =
  | "common.save"
  | "common.cancel"
  | "common.loading"
  | "common.error.network"
  | "common.error.unauthorized"
  | "a11y.close"
  | "a11y.menu"
  | "sos.alert.title"
  | "sos.alert.body"
  | "sos.confirm.send"
  | "session.action.verify"
  | "session.action.reverify"
  | "session.action.verifying"
  | "session.action.logout"
  | "session.secureConnection";

const authoritative: Record<CommonKey, string> = {
  "common.save": "儲存",
  "common.cancel": "取消",
  "common.loading": "載入中…",
  "common.error.network": "網路連線中斷",
  "common.error.unauthorized": "未授權存取",
  "a11y.close": "關閉",
  "a11y.menu": "選單",
  "sos.alert.title": "緊急求救",
  "sos.alert.body": "請確認要發送緊急求救訊號",
  "sos.confirm.send": "發送求救",
  "session.action.verify": "驗證並載入角色",
  "session.action.reverify": "重新驗證",
  "session.action.verifying": "驗證中…",
  "session.action.logout": "登出並清除",
  "session.secureConnection": "安全連線",
};

const translations: Record<Locale, Partial<Record<CommonKey, string>>> = {
  "zh-TW": authoritative,
  en: {
    "common.save": "Save",
    "common.cancel": "Cancel",
    "common.loading": "Loading…",
    "common.error.network": "Network unavailable",
    "common.error.unauthorized": "Unauthorized access",
    "a11y.close": "Close",
    "a11y.menu": "Menu",
    "sos.alert.title": "Emergency SOS",
    "sos.alert.body": "Confirm sending the emergency SOS signal",
    "sos.confirm.send": "Send SOS",
    "session.action.verify": "Verify & load role",
    "session.action.reverify": "Re-verify",
    "session.action.verifying": "Verifying…",
    "session.action.logout": "Log out & clear",
    "session.secureConnection": "Secure connection",
  },
  ja: {},
  th: {},
  ko: {},
};

type WarnSink = (message: string) => void;
let missingKeyWarner: WarnSink = (msg) => {
  if (typeof console !== "undefined" && console.warn) console.warn(msg);
};

export function setMissingKeyWarner(sink: WarnSink): WarnSink {
  const prev = missingKeyWarner;
  missingKeyWarner = sink;
  return prev;
}

export function t(locale: Locale, key: CommonKey): string {
  const entry = translations[locale];
  const localized = entry ? entry[key] : undefined;
  if (typeof localized === "string" && localized.length > 0) return localized;
  missingKeyWarner(`[i18n] missing key "${key}" for locale "${locale}", falling back to zh-TW`);
  return authoritative[key];
}

export function authoritativeText(key: CommonKey): string {
  return authoritative[key];
}

export function listKnownKeys(): readonly CommonKey[] {
  return Object.keys(authoritative) as CommonKey[];
}
