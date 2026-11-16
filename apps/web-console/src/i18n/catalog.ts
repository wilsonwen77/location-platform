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
  "devLogin.badge": "DEV ONLY · 示範登入",
  "devLogin.title": "指揮台身分驗證",
  "devLogin.hint.line1": "選擇示範帳號一鍵登入；或下方貼入 Bearer Token。",
  "devLogin.hint.line2": "正式環境此面板自動關閉（後端旗標 off）。",
  "devLogin.scanning": "掃描中…",
  "devLogin.empty": "尚無示範帳號",
  "devLogin.error.probeFailed": "後端未啟動或探測失敗",
  "devLogin.error.backendUnreachable": "無法連線到後端",
  "devLogin.error.loginFailed": "登入失敗",
  "session.heading.loggedIn": "目前登入情境",
  "session.heading.connecting": "連接目前工作階段",
  "session.tokenNoticeSuffix": "，重新整理或登出就會清除。",
  "session.sameOriginNote": "API 固定使用目前網站來源，不能改成其他網址。",
  "session.tokenLabel": "登入 Token",
  "session.tokenPlaceholder": "貼上 Bearer Token，不含 Bearer 字樣",
  "session.summary.ariaLabel": "目前使用者與授權範圍",
  "session.summary.user": "目前使用者",
  "session.summary.tenant": "客戶",
  "session.summary.role": "角色",
  "session.summary.roleUnassigned": "未指派",
  "session.summary.siteScope": "站點範圍",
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
    "devLogin.badge": "DEV ONLY · Demo Login",
    "devLogin.title": "Command Deck Identity Verification",
    "devLogin.hint.line1": "Pick a demo account to log in, or paste a Bearer Token below.",
    "devLogin.hint.line2": "This panel auto-hides in production (backend flag off).",
    "devLogin.scanning": "Scanning…",
    "devLogin.empty": "No demo accounts available",
    "devLogin.error.probeFailed": "Backend not reachable or probe failed",
    "devLogin.error.backendUnreachable": "Cannot reach backend",
    "devLogin.error.loginFailed": "Login failed",
    "session.heading.loggedIn": "Current session context",
    "session.heading.connecting": "Connect current work session",
    "session.tokenNoticeSuffix": ", cleared on refresh or logout.",
    "session.sameOriginNote": "API uses current site origin only, cannot change to other URL.",
    "session.tokenLabel": "Login Token",
    "session.tokenPlaceholder": "Paste Bearer Token without 'Bearer' prefix",
    "session.summary.ariaLabel": "Current user and authorized scope",
    "session.summary.user": "Current user",
    "session.summary.tenant": "Tenant",
    "session.summary.role": "Role",
    "session.summary.roleUnassigned": "Unassigned",
    "session.summary.siteScope": "Site scope",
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
