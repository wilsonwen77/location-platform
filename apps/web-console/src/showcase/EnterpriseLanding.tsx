// English-first enterprise landing overlay for LC1 showcase.
// Mounted from App.tsx when `?enterprise=1` or the "Enterprise" topbar button is clicked.
// Renders a full-viewport landing (hero + 3 feature cards + CTA to Emergency Map).
import { type CSSProperties } from "react";

interface Props {
  onOpenMap: () => void;
  onClose?: () => void;
}

export function EnterpriseLanding({ onOpenMap, onClose }: Props) {
  return (
    <div style={styles.root} data-testid="enterprise-landing">
      <header style={styles.topbar}>
        <div style={styles.brand}>
          <span style={styles.dot} />
          <span style={styles.brandText}>LC1</span>
          <span style={styles.brandSub}>Smart Location Platform</span>
        </div>
        <nav style={styles.nav}>
          <a href="#features" style={styles.navLink}>Features</a>
          <a href="#usecases" style={styles.navLink}>Use cases</a>
          <a href="#compliance" style={styles.navLink}>Compliance</a>
          <button style={styles.ctaBtn} onClick={onOpenMap}>Launch Demo</button>
          {onClose && (
            <button style={styles.textBtn} onClick={onClose} aria-label="Back to console">Console</button>
          )}
        </nav>
      </header>

      <section style={styles.hero}>
        <div style={styles.heroInner}>
          <div style={styles.heroBadge}>ENTERPRISE · DEMO</div>
          <h1 style={styles.h1}>
            Real-time location intelligence<br />for emergency response
          </h1>
          <p style={styles.heroSub}>
            LC1 fuses live positioning, medical and shelter POI data, and a true 3D cityscape into one operations
            map. Built for civil defense, disaster response, and enterprise safety teams.
          </p>
          <div style={styles.heroCtas}>
            <button style={styles.primaryCta} onClick={onOpenMap}>Open Live Map →</button>
            <a style={styles.secondaryCta} href="#features">See how it works</a>
          </div>
          <div style={styles.heroMeta}>
            <span>Taipei demo · 32 sample POIs · 3D city tiles</span>
            <span>·</span>
            <span>Privacy-first · Data stays on your platform</span>
          </div>
        </div>
      </section>

      <section id="features" style={styles.features}>
        <h2 style={styles.h2}>What enterprise teams get</h2>
        <div style={styles.cards}>
          <article style={styles.card}>
            <div style={styles.cardIcon}>🏥</div>
            <h3 style={styles.cardH}>Medical & Shelter Map</h3>
            <p style={styles.cardP}>
              Pre-loaded hospitals, clinics, pharmacies, air-raid and evacuation shelters.
              One click reveals capacity, hazards, and contact in Chinese or English.
            </p>
          </article>
          <article style={styles.card}>
            <div style={styles.cardIcon}>🏙️</div>
            <h3 style={styles.cardH}>True 3D Cityscape</h3>
            <p style={styles.cardP}>
              Self-hosted OpenMapTiles vector basemap with building-level extrusion.
              Pitch, rotate, zoom — just like Google Maps 3D, but no key, no quota, no tracking.
            </p>
          </article>
          <article style={styles.card}>
            <div style={styles.cardIcon}>🌐</div>
            <h3 style={styles.cardH}>Bilingual & Deployable</h3>
            <p style={styles.cardP}>
              Full Chinese / English UI from day one. Single-tenant deploy on your Cloudflare,
              Vercel, or on-prem. No customer data leaves your perimeter.
            </p>
          </article>
        </div>
      </section>

      <section id="usecases" style={styles.useSection}>
        <h2 style={styles.h2}>Use cases</h2>
        <ul style={styles.useList}>
          <li><strong>Civil defense drills</strong> — plot shelters, medical capacity, and routes in one view.</li>
          <li><strong>Enterprise safety</strong> — brief staff on nearest hospitals and evacuation points per site.</li>
          <li><strong>Field operations</strong> — bilingual overlay for mixed Chinese/English teams.</li>
          <li><strong>Public showcase</strong> — embed the 3D city view in presentations and reports.</li>
        </ul>
      </section>

      <section id="compliance" style={styles.complianceSection}>
        <h2 style={styles.h2}>Privacy & compliance posture</h2>
        <div style={styles.compliance}>
          <div style={styles.complianceItem}>
            <strong>No real PII in demo</strong>
            <span>Sample POI only. No patient names, no raw location trails.</span>
          </div>
          <div style={styles.complianceItem}>
            <strong>Consent-gated precision</strong>
            <span>Precise coordinates require explicit user consent before any export.</span>
          </div>
          <div style={styles.complianceItem}>
            <strong>Red-line gates</strong>
            <span>External dispatch, FHIR send, and production deploy require explicit human approval.</span>
          </div>
        </div>
      </section>

      <footer style={styles.footer}>
        <span>© 2026 X-Starry · LC1 Smart Location Platform · Demo build</span>
        <button style={styles.primaryCta} onClick={onOpenMap}>Launch Demo Map →</button>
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
  nav: { display: "flex", alignItems: "center", gap: 20 },
  navLink: { color: "#334155", textDecoration: "none", fontSize: 14 },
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
    fontWeight: 500,
    padding: "8px 18px",
    borderRadius: 6,
    cursor: "pointer",
  },

  hero: {
    padding: "80px 32px 96px",
    background: "linear-gradient(180deg, #f8fafc 0%, #e0e7ff 100%)",
  },
  heroInner: { maxWidth: 960, margin: "0 auto", textAlign: "left" },
  heroBadge: {
    display: "inline-block",
    padding: "4px 12px",
    background: "#1e293b",
    color: "#fff",
    fontSize: 11,
    fontWeight: 600,
    letterSpacing: 1.5,
    borderRadius: 4,
    marginBottom: 20,
  },
  h1: {
    fontSize: "clamp(32px, 5vw, 52px)",
    lineHeight: 1.1,
    fontWeight: 700,
    margin: "0 0 20px",
    letterSpacing: -0.5,
    color: "#0f172a",
    WebkitTextFillColor: "#0f172a",
    textShadow: "none",
    fontFamily: "inherit",
  },
  heroSub: { fontSize: 18, color: "#475569", maxWidth: 680, lineHeight: 1.6, margin: "0 0 32px" },
  heroCtas: { display: "flex", gap: 14, alignItems: "center", marginBottom: 24 },
  primaryCta: {
    background: "#0f172a",
    color: "#fff",
    border: "none",
    fontSize: 16,
    fontWeight: 600,
    padding: "14px 28px",
    borderRadius: 8,
    cursor: "pointer",
  },
  secondaryCta: { color: "#1a73e8", textDecoration: "none", fontSize: 15, fontWeight: 500 },
  heroMeta: { display: "flex", gap: 10, color: "#64748b", fontSize: 13, flexWrap: "wrap" },

  features: { padding: "72px 32px", maxWidth: 1100, margin: "0 auto" },
  h2: { fontSize: 32, fontWeight: 700, margin: "0 0 32px", letterSpacing: -0.3, color: "#0f172a", WebkitTextFillColor: "#0f172a", textShadow: "none", fontFamily: "inherit" },
  cards: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 20 },
  card: {
    background: "#fff",
    border: "1px solid #e2e8f0",
    borderRadius: 12,
    padding: 28,
    boxShadow: "0 1px 3px rgba(0,0,0,0.04)",
  },
  cardIcon: { fontSize: 32, marginBottom: 16 },
  cardH: { fontSize: 18, fontWeight: 600, margin: "0 0 10px", color: "#0f172a", WebkitTextFillColor: "#0f172a", textShadow: "none", fontFamily: "inherit" },
  cardP: { fontSize: 14, color: "#475569", lineHeight: 1.6, margin: 0 },

  useSection: { padding: "48px 32px", maxWidth: 960, margin: "0 auto" },
  useList: { listStyle: "none", padding: 0, margin: 0, display: "flex", flexDirection: "column", gap: 14 },

  complianceSection: { padding: "48px 32px 72px", maxWidth: 1100, margin: "0 auto" },
  compliance: { display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 18 },
  complianceItem: {
    background: "#fff",
    border: "1px solid #e2e8f0",
    borderLeft: "4px solid #10b981",
    borderRadius: 8,
    padding: "18px 20px",
    display: "flex",
    flexDirection: "column",
    gap: 6,
  },

  footer: {
    padding: "32px",
    borderTop: "1px solid #e2e8f0",
    background: "#0f172a",
    color: "#cbd5e1",
    display: "flex",
    justifyContent: "space-between",
    alignItems: "center",
    flexWrap: "wrap",
    gap: 16,
    fontSize: 13,
  },
};

export default EnterpriseLanding;
