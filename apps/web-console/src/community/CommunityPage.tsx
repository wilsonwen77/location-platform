// LC1 社群頁（公告 + 外連）
// Wilson 2026-12-17: 粉絲團 A+B — 站內公告頁 + 社群外連入口
// Lazy-loaded from App.tsx; 透過 ?view=community 或 topbar 「🌿 社群」按鈕打開
import type { CSSProperties } from "react";

type Locale = "zh-TW" | "en";

interface Props {
  locale: Locale;
  onClose: () => void;
}

interface Announcement {
  date: string;
  titleZh: string;
  titleEn: string;
  bodyZh: string;
  bodyEn: string;
  tag?: "release" | "data" | "notice";
}

const ANNOUNCEMENTS: Announcement[] = [
  {
    date: "2026-12-17",
    titleZh: "新增桃園市 5,983 筆防空避難所",
    titleEn: "Added 5,983 air-raid shelters in Taoyuan",
    bodyZh: "合併雙北桃園三縣市、共 12,613 筆公開資料。避難所橘圈點擊可查看類型標籤。",
    bodyEn: "Merged Taipei + New Taipei + Taoyuan datasets, total 12,613 shelters. Click orange marker to see shelter-type pill.",
    tag: "data",
  },
  {
    date: "2026-12-17",
    titleZh: "3D 建築漸進虛化 + 效能優化",
    titleEn: "Progressive 3D fade + perf tuning",
    bodyZh: "遠端建築從無到朦朧到清晰、縮放更順。首頁選單改清爽 Google Blue 配色、maplibre lazy-load 讓首頁瞬開。",
    bodyEn: "Buildings fade smoothly across zoom levels. Home menu refreshed to Google Blue, maplibre lazy-loaded for instant home.",
    tag: "release",
  },
  {
    date: "2026-12-17",
    titleZh: "避難所 FHIR R4 匯出 PoC",
    titleEn: "Shelter FHIR R4 export PoC",
    bodyZh: "資源清單 shelter tab 點「💊 FHIR」可下載標準 FHIR Bundle (Location resources)、含內建 validator。",
    bodyEn: "Resource panel shelter tab → 💊 FHIR button exports HL7 FHIR R4 Bundle with built-in validator.",
    tag: "release",
  },
];

// 2026-12-17 Wilson 可補真實 URL；先 placeholder（connect 後就會變連結）
const SOCIAL_LINKS = [
  { name: "GitHub", icon: "⌨", url: "", ready: false },
  { name: "Facebook", icon: "📘", url: "", ready: false },
  { name: "Instagram", icon: "📷", url: "", ready: false },
  { name: "X / Twitter", icon: "🐦", url: "", ready: false },
];

const T: Record<Locale, Record<string, string>> = {
  "zh-TW": {
    title: "LC1 社群",
    sub: "公益專案 · 開源 · 無追蹤",
    announcementsH: "📢 最新公告",
    followH: "🌿 追蹤我們",
    followNote: "官方頻道陸續上線中、歡迎回頭看",
    closeLabel: "返回",
    tagRelease: "更新",
    tagData: "資料",
    tagNotice: "公告",
    comingSoon: "即將上線",
  },
  en: {
    title: "LC1 Community",
    sub: "Public-good · Open source · No tracking",
    announcementsH: "📢 Latest News",
    followH: "🌿 Follow Us",
    followNote: "Official channels coming online — check back soon.",
    closeLabel: "Back",
    tagRelease: "Release",
    tagData: "Data",
    tagNotice: "Notice",
    comingSoon: "Coming soon",
  },
};

export function CommunityPage({ locale, onClose }: Props) {
  const t = (k: string) => T[locale][k] ?? k;
  const tagLabel = (tag?: Announcement["tag"]) => {
    if (tag === "release") return t("tagRelease");
    if (tag === "data") return t("tagData");
    return t("tagNotice");
  };
  return (
    <div style={styles.root}>
      <header style={styles.topbar}>
        <div style={styles.brand}>
          <span style={styles.dot} />
          <span style={styles.brandText}>LC1</span>
          <span style={styles.brandSub}>{t("sub")}</span>
        </div>
        <button style={styles.closeBtn} onClick={onClose}>← {t("closeLabel")}</button>
      </header>

      <section style={styles.hero}>
        <h1 style={styles.h1}>{t("title")}</h1>
        <p style={styles.heroSub}>{t("sub")}</p>
      </section>

      <section style={styles.section}>
        <h2 style={styles.h2}>{t("announcementsH")}</h2>
        <ul style={styles.list}>
          {ANNOUNCEMENTS.map((a, i) => (
            <li key={i} style={styles.item}>
              <div style={styles.itemMeta}>
                <time style={styles.date}>{a.date}</time>
                {a.tag && (
                  <span style={{ ...styles.tag, background: a.tag === "release" ? "#1a73e8" : a.tag === "data" ? "#0f9d58" : "#5f6368" }}>
                    {tagLabel(a.tag)}
                  </span>
                )}
              </div>
              <h3 style={styles.itemH}>{locale === "zh-TW" ? a.titleZh : a.titleEn}</h3>
              <p style={styles.itemP}>{locale === "zh-TW" ? a.bodyZh : a.bodyEn}</p>
            </li>
          ))}
        </ul>
      </section>

      <section style={styles.section}>
        <h2 style={styles.h2}>{t("followH")}</h2>
        <p style={styles.note}>{t("followNote")}</p>
        <div style={styles.socialRow}>
          {SOCIAL_LINKS.map((s) => s.ready && s.url ? (
            <a key={s.name} href={s.url} target="_blank" rel="noopener noreferrer" style={styles.socialBtn}>
              <span style={styles.socialIcon}>{s.icon}</span>
              <span>{s.name}</span>
            </a>
          ) : (
            <span key={s.name} style={{ ...styles.socialBtn, ...styles.socialDisabled }} title={t("comingSoon")}>
              <span style={styles.socialIcon}>{s.icon}</span>
              <span>{s.name}</span>
              <small style={styles.soon}>{t("comingSoon")}</small>
            </span>
          ))}
        </div>
      </section>

      <footer style={styles.footer}>
        <span>LC1 · © 2026 · Public-good project</span>
      </footer>
    </div>
  );
}

const styles: Record<string, CSSProperties> = {
  root: {
    position: "fixed", inset: 0, zIndex: 9000,
    background: "#f8fafc",
    overflow: "auto",
    fontFamily: "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Noto Sans TC', sans-serif",
    color: "#1f2d3d",
  },
  topbar: {
    position: "sticky", top: 0, zIndex: 10,
    display: "flex", justifyContent: "space-between", alignItems: "center",
    padding: "14px 32px",
    background: "rgba(255,255,255,0.92)", backdropFilter: "blur(8px)",
    borderBottom: "1px solid #e5e7eb",
  },
  brand: { display: "flex", alignItems: "center", gap: 10 },
  dot: { width: 10, height: 10, borderRadius: 5, background: "#1a73e8" },
  brandText: { fontSize: 18, fontWeight: 700 },
  brandSub: { fontSize: 13, color: "#64748b" },
  closeBtn: {
    background: "#e8f0fe", color: "#1a73e8", border: "none",
    borderRadius: 18, padding: "8px 16px", fontWeight: 600, cursor: "pointer", fontSize: 13,
  },
  hero: {
    padding: "48px 32px 32px", maxWidth: 1080, margin: "0 auto",
  },
  h1: { fontSize: 32, fontWeight: 800, margin: 0, letterSpacing: -0.5 },
  heroSub: { fontSize: 15, color: "#64748b", marginTop: 6 },
  section: { maxWidth: 1080, margin: "0 auto", padding: "16px 32px 32px" },
  h2: { fontSize: 20, fontWeight: 700, marginBottom: 16, color: "#0f172a" },
  note: { fontSize: 14, color: "#64748b", marginTop: -8, marginBottom: 16 },
  list: { listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 12 },
  item: {
    background: "#fff", border: "1px solid #e5e7eb", borderRadius: 10,
    padding: "16px 20px", boxShadow: "0 1px 3px rgba(0,0,0,0.04)",
  },
  itemMeta: { display: "flex", alignItems: "center", gap: 10, marginBottom: 6 },
  date: { fontSize: 12, color: "#64748b" },
  tag: { fontSize: 10, fontWeight: 700, color: "#fff", padding: "2px 8px", borderRadius: 4, letterSpacing: 0.5 },
  itemH: { fontSize: 16, fontWeight: 700, margin: "4px 0", color: "#0f172a" },
  itemP: { fontSize: 14, color: "#334155", margin: 0, lineHeight: 1.6 },
  socialRow: { display: "flex", gap: 10, flexWrap: "wrap" },
  socialBtn: {
    display: "inline-flex", alignItems: "center", gap: 8,
    padding: "10px 16px", borderRadius: 10,
    background: "#fff", border: "1px solid #dadce0",
    color: "#3c4043", fontSize: 14, fontWeight: 600,
    textDecoration: "none", cursor: "pointer",
  },
  socialIcon: { fontSize: 18 },
  socialDisabled: { opacity: 0.6, cursor: "not-allowed" },
  soon: { fontSize: 11, color: "#64748b", marginLeft: 4 },
  footer: {
    textAlign: "center", padding: 24, color: "#94a3b8", fontSize: 12,
    borderTop: "1px solid #e5e7eb", marginTop: 24,
  },
};
