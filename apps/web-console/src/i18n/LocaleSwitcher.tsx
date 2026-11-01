import { localeLabel, localeLanguageLabel, supportedLocales, type Locale } from "./catalog.ts";

export function LocaleSwitcher({ value, onChange }: { value: Locale; onChange: (locale: Locale) => void }) {
  return <label aria-label={localeLanguageLabel(value)}><span>{localeLanguageLabel(value)}</span><select value={value} onChange={(event) => onChange(event.target.value as Locale)}>
    {supportedLocales.map((locale) => <option key={locale} value={locale}>{localeLabel(locale)}</option>)}
  </select></label>;
}
