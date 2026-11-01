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
