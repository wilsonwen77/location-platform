// Bilingual enterprise landing overlay for LC1 showcase.
// Mounted from App.tsx when `?enterprise=1` or the "Enterprise" topbar button is clicked.
// Renders a full-viewport landing (hero + 3 feature cards + CTA to Emergency Map).
import { useState, type CSSProperties } from "react";

type Locale = "zh-TW" | "en";

interface Props {
  onOpenMap: () => void;
  onClose?: () => void;
  defaultLocale?: Locale;
}

const T: Record<Locale, Record<string, string>> = {
  "zh-TW": {
    brandSub: "公益專案 · 緊急應變地圖",
    navFeatures: "功能",
    navUsecases: "應用情境",
    navCompliance: "法遵",
    navCta: "開始展示",
    navConsole: "返回控制台",
    heroBadge: "🌱 公益 · 非營利 · 開源",
    heroH1A: "即時位置情資",
    heroH1B: "為緊急應變而生",
    heroSub: "LC1 是一個公益性質的開源專案、不收費、不追蹤、不綁 API key。整合即時定位、醫療與避難所 POI 資料、真實 3D 城市地景於一張作戰地圖、為民防、災害應變、公民團體打造。",
    publicGoodH: "為什麼說這是公益？",
    publicGoodP1: "完全免費、無訂閱、無廣告",
    publicGoodP2: "只用開放資料（data.gov.tw / OSM / 公益 OSRM / ArcGIS 公開服務）",
    publicGoodP3: "原始碼開源、允許任何民間或政府單位自架",
    publicGoodP4: "無追蹤 cookie、無遙測、精確座標需用戶同意",
    heroCta: "開啟即時地圖 →",
    heroSecondary: "了解運作方式",
    heroMetaA: "台北展示 · 32 筆示意 POI · 3D 城市 tiles",
    heroMetaB: "隱私優先 · 資料留在你的平台",
    featuresH2: "企業團隊可得到什麼",
    f1H: "醫療與避難地圖",
    f1P: "預載醫院、診所、藥局、防空避難所、疏散點。點一下即顯容量、危害、聯絡資訊、支援中英文。",
    f2H: "真實 3D 城市地景",
    f2P: "自架 OpenMapTiles 向量底圖、建築級別立體化。俯仰、旋轉、縮放都有、如同 Google Maps 3D、但無 key、無配額、無追蹤。",
    f3H: "雙語 · 可部署",
    f3P: "開箱即支援中英雙語介面。可單租戶部署於 Cloudflare、Vercel 或地端機房。客戶資料不離開你的邊界。",
    useH2: "應用情境",
    use1: "**民防演習** — 將避難所、醫療容量、路線整合於同一視圖。",
    use2: "**企業安全** — 為各據點員工簡報最近醫院與疏散點。",
    use3: "**現場作戰** — 中英混編團隊的雙語疊層。",
    use4: "**公開展示** — 將 3D 城市視角嵌入簡報與報告。",
    compH2: "隱私與法遵姿態",
    c1H: "展示版無真實 PII",
    c1P: "僅示意 POI。無病患姓名、無原始位置軌跡。",
    c2H: "精確度需同意閘",
    c2P: "精確座標需使用者明確同意後才可匯出。",
    c3H: "紅線閘門",
    c3P: "對外派遣、FHIR 送出、正式部署需人類明確核准。",
    footer: "© 2026 X-Starry · LC1 智慧定位平台 · 展示版",
    footerCta: "啟動展示地圖 →",
    langBtn: "EN",
  },
  "en": {
    brandSub: "Public-good · Emergency Response Map",
    navFeatures: "Features",
    navUsecases: "Use cases",
    navCompliance: "Compliance",
    navCta: "Launch Demo",
    navConsole: "Console",
    heroBadge: "🌱 PUBLIC GOOD · NON-PROFIT · OPEN SOURCE",
    heroH1A: "Real-time location intelligence",
    heroH1B: "for emergency response",
    heroSub: "LC1 is a public-good open source project — free, no tracking, no API keys. It fuses live positioning, medical and shelter POI data, and a true 3D cityscape into one operations map, built for civil defense, disaster response, and citizen groups.",
    publicGoodH: "Why is this public-good?",
    publicGoodP1: "Completely free — no subscription, no ads",
    publicGoodP2: "Open data only (data.gov.tw / OSM / public OSRM / ArcGIS public)",
    publicGoodP3: "Open source — any civic or government org may self-host",
    publicGoodP4: "No tracking cookies, no telemetry, precise coordinates are consent-gated",
    heroCta: "Open Live Map →",
    heroSecondary: "See how it works",
    heroMetaA: "Taipei demo · 32 sample POIs · 3D city tiles",
    heroMetaB: "Privacy-first · Data stays on your platform",
    featuresH2: "What enterprise teams get",
    f1H: "Medical & Shelter Map",
    f1P: "Pre-loaded hospitals, clinics, pharmacies, air-raid and evacuation shelters. One click reveals capacity, hazards, and contact in Chinese or English.",
    f2H: "True 3D Cityscape",
    f2P: "Self-hosted OpenMapTiles vector basemap with building-level extrusion. Pitch, rotate, zoom — just like Google Maps 3D, but no key, no quota, no tracking.",
    f3H: "Bilingual & Deployable",
    f3P: "Full Chinese / English UI from day one. Single-tenant deploy on your Cloudflare, Vercel, or on-prem. No customer data leaves your perimeter.",
    useH2: "Use cases",
    use1: "**Civil defense drills** — plot shelters, medical capacity, and routes in one view.",
    use2: "**Enterprise safety** — brief staff on nearest hospitals and evacuation points per site.",
    use3: "**Field operations** — bilingual overlay for mixed Chinese/English teams.",
    use4: "**Public showcase** — embed the 3D city view in presentations and reports.",
    compH2: "Privacy & compliance posture",
    c1H: "No real PII in demo",
    c1P: "Sample POI only. No patient names, no raw location trails.",
    c2H: "Consent-gated precision",
    c2P: "Precise coordinates require explicit user consent before any export.",
    c3H: "Red-line gates",
    c3P: "External dispatch, FHIR send, and production deploy require explicit human approval.",
    footer: "© 2026 X-Starry · LC1 Smart Location Platform · Demo build",
    footerCta: "Launch Demo Map →",
    langBtn: "中",
  },
};

// markdown-ish **bold** → <strong>
function renderUse(s: string): React.ReactNode {
  const parts = s.split(/\*\*(.+?)\*\*/);
  return parts.map((p, i) => (i % 2 === 1 ? <strong key={i}>{p}</strong> : p));
}

export function EnterpriseLanding({ onOpenMap, onClose, defaultLocale = "en" }: Props) {
  const [locale, setLocale] = useState<Locale>(defaultLocale);
  const t = (k: string) => T[locale][k] ?? k;
  return (
    <div style={styles.root} data-testid="enterprise-landing">
      <header style={styles.topbar}>
        <div style={styles.brand}>
          <span style={styles.dot} />
          <span style={styles.brandText}>LC1</span>
          <span style={styles.brandSub}>{t("brandSub")}</span>
        </div>
        <nav style={styles.nav}>
          <a href="#features" style={styles.navLink}>{t("navFeatures")}</a>
          <a href="#usecases" style={styles.navLink}>{t("navUsecases")}</a>
          <a href="#compliance" style={styles.navLink}>{t("navCompliance")}</a>
          <button
            style={styles.langBtn}
            onClick={() => setLocale((l) => l === "en" ? "zh-TW" : "en")}
            aria-label="Toggle language"
          >{t("langBtn")}</button>
          <button style={styles.ctaBtn} onClick={onOpenMap}>{t("navCta")}</button>
          {onClose && (
            <button style={styles.textBtn} onClick={onClose} aria-label={t("navConsole")}>{t("navConsole")}</button>
          )}
        </nav>
      </header>

      <section style={styles.hero}>
        <div style={styles.heroInner}>
          <div style={styles.heroBadge}>{t("heroBadge")}</div>
          <h1 style={styles.h1}>
            {t("heroH1A")}<br />{t("heroH1B")}
          </h1>
          <p style={styles.heroSub}>{t("heroSub")}</p>
          <div style={styles.heroCtas}>
            <button style={styles.primaryCta} onClick={onOpenMap}>{t("heroCta")}</button>
            <a style={styles.secondaryCta} href="#features">{t("heroSecondary")}</a>
          </div>
          <div style={styles.heroMeta}>
            <span>{t("heroMetaA")}</span>
            <span>·</span>
            <span>{t("heroMetaB")}</span>
          </div>
        </div>
      </section>

      <section style={styles.publicGoodBanner}>
        <div style={styles.publicGoodInner}>
          <h2 style={styles.publicGoodH2}>🌱 {t("publicGoodH")}</h2>
          <div style={styles.publicGoodGrid}>
            <div style={styles.publicGoodItem}>✓ {t("publicGoodP1")}</div>
            <div style={styles.publicGoodItem}>✓ {t("publicGoodP2")}</div>
            <div style={styles.publicGoodItem}>✓ {t("publicGoodP3")}</div>
            <div style={styles.publicGoodItem}>✓ {t("publicGoodP4")}</div>
          </div>
        </div>
      </section>

      <section id="features" style={styles.features}>
        <h2 style={styles.h2}>{t("featuresH2")}</h2>
        <div style={styles.cards}>
          <article style={styles.card}>
            <div style={styles.cardIcon}>🏥</div>
            <h3 style={styles.cardH}>{t("f1H")}</h3>
            <p style={styles.cardP}>{t("f1P")}</p>
          </article>
          <article style={styles.card}>
            <div style={styles.cardIcon}>🏙️</div>
            <h3 style={styles.cardH}>{t("f2H")}</h3>
            <p style={styles.cardP}>{t("f2P")}</p>
          </article>
          <article style={styles.card}>
            <div style={styles.cardIcon}>🌐</div>
            <h3 style={styles.cardH}>{t("f3H")}</h3>
            <p style={styles.cardP}>{t("f3P")}</p>
          </article>
        </div>
      </section>

      <section id="usecases" style={styles.useSection}>
        <h2 style={styles.h2}>{t("useH2")}</h2>
        <ul style={styles.useList}>
          <li>{renderUse(t("use1"))}</li>
          <li>{renderUse(t("use2"))}</li>
          <li>{renderUse(t("use3"))}</li>
          <li>{renderUse(t("use4"))}</li>
        </ul>
      </section>

      <section id="compliance" style={styles.complianceSection}>
        <h2 style={styles.h2}>{t("compH2")}</h2>
        <div style={styles.compliance}>
          <div style={styles.complianceItem}>
            <strong>{t("c1H")}</strong>
            <span>{t("c1P")}</span>
          </div>
          <div style={styles.complianceItem}>
            <strong>{t("c2H")}</strong>
            <span>{t("c2P")}</span>
          </div>
          <div style={styles.complianceItem}>
            <strong>{t("c3H")}</strong>
            <span>{t("c3P")}</span>
          </div>
        </div>
      </section>

      <footer style={styles.footer}>
        <span>{t("footer")}</span>
        <button style={styles.primaryCta} onClick={onOpenMap}>{t("footerCta")}</button>
      </footer>
    </div>
  );
}

const styles: Record<string, CSSProperties> = {
  root: {
    position: "fixed",
    inset: 0,
    overflow: "auto",
    background: "#f8fafc",
    fontFamily: "-apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif",
    color: "#0f172a",
    zIndex: 9999,
  },
  topbar: {
    position: "sticky",
    top: 0,
    background: "rgba(255,255,255,0.92)",
    backdropFilter: "saturate(160%) blur(10px)",
    borderBottom: "1px solid #e2e8f0",
    padding: "12px 32px",
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    zIndex: 10,
  },
  brand: { display: "flex", alignItems: "center", gap: 10 },
  dot: { width: 10, height: 10, borderRadius: 5, background: "#1a73e8", display: "inline-block" },
  brandText: { fontSize: 18, fontWeight: 700, letterSpacing: 0.5 },
  brandSub: { fontSize: 13, color: "#64748b" },
  nav: { display: "flex", alignItems: "center", gap: 16 },
  navLink: { color: "#334155", textDecoration: "none", fontSize: 14 },
  langBtn: {
    background: "#e8f0fe",
    color: "#1a73e8",
    border: "1px solid #1a73e8",
    fontSize: 13,
    fontWeight: 600,
    padding: "6px 12px",
    borderRadius: 6,
    cursor: "pointer",
    minWidth: 36,
  },
  textBtn: {
    background: "transparent",
    border: "1px solid #cbd5e1",
    color: "#334155",
    fontSize: 13,
    padding: "7px 14px",
    borderRadius: 6,
    cursor: "pointer",
  },
  ctaBtn: {
    background: "#1a73e8",
    color: "#fff",
    border: "none",
    fontSize: 14,
    fontWeight: 600,
    padding: "9px 18px",
    borderRadius: 6,
    cursor: "pointer",
  },
  hero: {
    padding: "72px 32px",
    background: "linear-gradient(135deg, #0f172a 0%, #1e293b 50%, #0b3b7a 100%)",
    color: "#f8fafc",
  },
  heroInner: { maxWidth: 1040, margin: "0 auto" },
  heroBadge: {
    display: "inline-block",
    background: "rgba(26,115,232,0.2)",
    border: "1px solid rgba(26,115,232,0.5)",
    color: "#60a5fa",
    fontSize: 12,
    fontWeight: 600,
    letterSpacing: 1.5,
    padding: "5px 12px",
    borderRadius: 4,
    marginBottom: 20,
  },
  h1: {
    fontSize: "clamp(32px, 5vw, 56px)",
    fontWeight: 700,
    lineHeight: 1.1,
    letterSpacing: -0.5,
    margin: "0 0 20px",
    color: "#f8fafc",
    WebkitTextFillColor: "#f8fafc",
    textShadow: "none",
    fontFamily: "inherit",
  },
  heroSub: {
    fontSize: 18,
    lineHeight: 1.6,
    color: "#cbd5e1",
    maxWidth: 680,
    marginBottom: 32,
  },
  heroCtas: { display: "flex", gap: 14, alignItems: "center", flexWrap: "wrap" },
  primaryCta: {
    background: "#1a73e8",
    color: "#fff",
    border: "none",
    fontSize: 15,
    fontWeight: 600,
    padding: "14px 24px",
    borderRadius: 8,
    cursor: "pointer",
    boxShadow: "0 4px 14px rgba(26,115,232,0.4)",
  },
  secondaryCta: {
    color: "#60a5fa",
    textDecoration: "none",
    fontSize: 14,
    borderBottom: "1px solid rgba(96,165,250,0.4)",
    padding: "4px 0",
  },
  heroMeta: {
    marginTop: 32,
    fontSize: 13,
    color: "#94a3b8",
    display: "flex",
    gap: 10,
    flexWrap: "wrap",
  },
  publicGoodBanner: {
    background: "linear-gradient(90deg, #0f9d58 0%, #0d8a4a 100%)",
    color: "#fff",
    padding: "40px 32px",
  },
  publicGoodInner: { maxWidth: 1040, margin: "0 auto" },
  publicGoodH2: {
    fontSize: 24,
    fontWeight: 700,
    margin: "0 0 20px",
    color: "#fff",
    WebkitTextFillColor: "#fff",
    textShadow: "none",
    fontFamily: "inherit",
  },
  publicGoodGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
    gap: 12,
  },
  publicGoodItem: {
    fontSize: 15,
    lineHeight: 1.5,
    padding: "10px 14px",
    background: "rgba(255,255,255,0.12)",
    borderRadius: 6,
  },
  features: { padding: "72px 32px", maxWidth: 1040, margin: "0 auto" },
  h2: {
    fontSize: 32,
    fontWeight: 700,
    margin: "0 0 32px",
    color: "#0f172a",
    WebkitTextFillColor: "#0f172a",
    textShadow: "none",
    fontFamily: "inherit",
  },
  cards: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
    gap: 20,
  },
  card: {
    background: "#fff",
    border: "1px solid #e2e8f0",
    borderRadius: 10,
    padding: "28px 24px",
    boxShadow: "0 1px 3px rgba(0,0,0,0.05)",
  },
  cardIcon: { fontSize: 32, marginBottom: 12 },
  cardH: {
    fontSize: 18,
    fontWeight: 600,
    margin: "0 0 10px",
    color: "#0f172a",
    WebkitTextFillColor: "#0f172a",
    textShadow: "none",
    fontFamily: "inherit",
  },
  cardP: { fontSize: 14, lineHeight: 1.6, color: "#475569", margin: 0 },
  useSection: { padding: "64px 32px", maxWidth: 1040, margin: "0 auto" },
  useList: { fontSize: 15, lineHeight: 2, color: "#334155", paddingLeft: 20 },
  complianceSection: { padding: "64px 32px", maxWidth: 1040, margin: "0 auto" },
  compliance: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))",
    gap: 18,
  },
  complianceItem: {
    background: "#f1f5f9",
    borderLeft: "3px solid #1a73e8",
    padding: "16px 20px",
    borderRadius: 4,
    display: "flex",
    flexDirection: "column",
    gap: 6,
    fontSize: 14,
    color: "#334155",
  },
  footer: {
    padding: "32px",
    background: "#0f172a",
    color: "#94a3b8",
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 16,
    fontSize: 13,
  },
};
