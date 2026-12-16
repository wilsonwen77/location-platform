// 右側浮動資訊卡：點 marker 後顯示 POI 細節。
import type { CSSProperties } from "react";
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
      </div>
    </aside>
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
};

export default PoiCard;
