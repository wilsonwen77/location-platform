import zhTWJson from "./locales/zh-TW.json";
import enJson from "./locales/en.json";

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
  | "session.secureConnection"
  | "devLogin.badge"
  | "devLogin.title"
  | "devLogin.hint.line1"
  | "devLogin.hint.line2"
  | "devLogin.scanning"
  | "devLogin.empty"
  | "devLogin.error.probeFailed"
  | "devLogin.error.backendUnreachable"
  | "devLogin.error.loginFailed"
  | "session.heading.loggedIn"
  | "session.heading.connecting"
  | "session.tokenNoticeSuffix"
  | "session.sameOriginNote"
  | "session.tokenLabel"
  | "session.tokenPlaceholder"
  | "session.summary.ariaLabel"
  | "session.summary.user"
  | "session.summary.tenant"
  | "session.summary.role"
  | "session.summary.roleUnassigned"
  | "session.summary.siteScope";

const authoritative = zhTWJson as Record<CommonKey, string>;

const translations: Record<Locale, Partial<Record<CommonKey, string>>> = {
  "zh-TW": authoritative,
  en: enJson as Partial<Record<CommonKey, string>>,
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
