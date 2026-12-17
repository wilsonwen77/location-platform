// 右側浮動資訊卡：點 marker 後顯示 POI 細節。
import { useEffect, useState, type CSSProperties } from "react";
import { type Poi, POI_COLORS, POI_GLYPHS } from "./poiData";
import { tShowcase, type ShowcaseLocale } from "./i18nShowcase";

interface Props {
  poi: Poi;
  locale: ShowcaseLocale;
  onClose: () => void;
}

export function PoiCard({ poi, locale, onClose }: Props) {
  const t = (key: string) => tShowcase(locale, key);
  const name = poi.name[locale];
  const address = poi.address?.[locale];
  const categoryLabel = t(`showcase.card.category.${poi.kind}`);
  const color = POI_COLORS[poi.kind];
  const glyph = POI_GLYPHS[poi.kind];

  return (
    <aside style={styles.card} role="dialog" aria-label={name}>
      <div style={{ ...styles.header, background: color }}>
        <div style={styles.glyph}>{glyph}</div>
        <div style={styles.headerText}>
          <div style={styles.name}>{name}</div>
          <div style={styles.category}>{categoryLabel}</div>
        </div>
        <button style={styles.closeBtn} onClick={onClose} aria-label={t("showcase.action.close")}>✕</button>
      </div>
      <div style={styles.body}>
        {address && (
          <Row label={t("showcase.card.address")} value={address} />
        )}
        {poi.phone && (
          <Row label={t("showcase.card.phone")} value={poi.phone} />
        )}
        {typeof poi.capacity === "number" && (
          <Row label={t("showcase.card.capacity")} value={poi.capacity.toLocaleString()} />
        )}
        {poi.hazards && poi.hazards.length > 0 && (
          <Row label={t("showcase.card.hazards")} value={poi.hazards.join(" · ")} />
        )}
        <Row label={t("showcase.card.type")} value={categoryLabel} />
        <div style={styles.coords}>
          {poi.lat.toFixed(5)}, {poi.lng.toFixed(5)}
        </div>
        {(poi.wikiUrl || poi.website) && (
          <div style={styles.linksRow}>
            {poi.wikiUrl && <a href={poi.wikiUrl} target="_blank" rel="noopener noreferrer" style={styles.linkChip}>📖 {t("showcase.card.wiki")}</a>}
            {poi.website && <a href={poi.website} target="_blank" rel="noopener noreferrer" style={styles.linkChip}>🌐 {t("showcase.card.website")}</a>}
          </div>
        )}
        {poi.wikiUrl && <WikiSummary wikiUrl={poi.wikiUrl} locale={locale} />}
      </div>
    </aside>
  );
}

// F2 從 zh.wikipedia.org REST API 拉條目第一段摘要
function WikiSummary({ wikiUrl, locale }: { wikiUrl: string; locale: ShowcaseLocale }) {
  const [summary, setSummary] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    let cancelled = false;
    // wikiUrl: https://zh.wikipedia.org/wiki/<title> → 取 title（先 decode 再 encode、避免 double-encode）
    const m = /\/wiki\/(.+)$/.exec(wikiUrl);
    if (!m) { setLoading(false); setErr("no-title"); return; }
    let rawTitle: string;
    try { rawTitle = decodeURIComponent(m[1]); } catch { rawTitle = m[1]; }
    // zh-hant variant：wiki REST 預設可能回簡體、用 Accept-Language 引導回繁體
    const host = locale === "en" ? "en.wikipedia.org" : "zh.wikipedia.org";
    fetch(`https://${host}/api/rest_v1/page/summary/${encodeURIComponent(rawTitle)}`, {
      headers: locale === "en" ? {} : { "Accept-Language": "zh-Hant,zh-TW;q=0.9,zh;q=0.8" },
    })
      .then((r) => r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`)))
      .then((j) => { if (!cancelled) { setSummary((j as { extract?: string }).extract ?? null); setLoading(false); } })
      .catch((e) => { if (!cancelled) { setErr((e as Error).message); setLoading(false); } });
    return () => { cancelled = true; };
  }, [wikiUrl, locale]);
  if (loading) return <div style={styles.wikiLoading}>{tShowcase(locale, "showcase.card.wikiLoading")}</div>;
  if (err || !summary) return null;
  return (
    <div style={styles.wikiBox}>
      <div style={styles.wikiTitle}>{tShowcase(locale, "showcase.card.wikiExcerpt")}</div>
      <div style={styles.wikiBody}>{summary.length > 220 ? summary.slice(0, 220) + "…" : summary}</div>
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div style={styles.row}>
      <div style={styles.rowLabel}>{label}</div>
      <div style={styles.rowValue}>{value}</div>
    </div>
  );
}

const styles: Record<string, CSSProperties> = {
  card: {
    position: "absolute",
    right: 12,
    top: 72,
    width: "min(320px, 92vw)",
    background: "#fff",
    borderRadius: 12,
    boxShadow: "0 4px 12px rgba(0,0,0,0.16)",
    zIndex: 25,
    overflow: "hidden",
  },
  header: {
    display: "flex",
    alignItems: "center",
    gap: 10,
    padding: "12px 12px 12px 14px",
    color: "#fff",
  },
  glyph: { fontSize: 24, lineHeight: 1 },
  headerText: { flex: 1, minWidth: 0 },
  name: { fontSize: 15, fontWeight: 600, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" },
  category: { fontSize: 12, opacity: 0.9, marginTop: 2 },
  closeBtn: {
    width: 28,
    height: 28,
    border: "none",
    background: "rgba(255,255,255,0.2)",
    color: "#fff",
    borderRadius: 14,
    cursor: "pointer",
    fontSize: 12,
  },
  body: { padding: 14 },
  row: { display: "flex", gap: 10, padding: "6px 0", borderBottom: "1px solid #f1f3f4" },
  rowLabel: { width: 72, fontSize: 12, color: "#5f6368", flexShrink: 0 },
  rowValue: { flex: 1, fontSize: 13, color: "#202124", wordBreak: "break-word" },
  coords: { marginTop: 10, fontSize: 11, color: "#80868b", fontFamily: "ui-monospace, Menlo, monospace" },
  linksRow: { display: "flex", gap: 6, marginTop: 10, flexWrap: "wrap" },
  linkChip: { padding: "4px 10px", background: "#e8f0fe", color: "#1a73e8", textDecoration: "none", borderRadius: 12, fontSize: 12, fontWeight: 500 },
  wikiLoading: { marginTop: 10, padding: "8px 10px", fontSize: 12, color: "#80868b", background: "#f8f9fa", borderRadius: 6 },
  wikiBox: { marginTop: 10, padding: "10px 12px", background: "#f8f9fa", borderRadius: 6, borderLeft: "3px solid #1a73e8" },
  wikiTitle: { fontSize: 11, color: "#1a73e8", fontWeight: 600, marginBottom: 4, textTransform: "uppercase", letterSpacing: 0.4 },
  wikiBody: { fontSize: 12, color: "#3c4043", lineHeight: 1.5 },
};

export default PoiCard;
