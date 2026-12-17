import { AbsoluteFill } from "remotion";
import { COLORS } from "../timing";

interface AppChromeProps {
  activeTab?: "all" | "medical" | "shelter";
  showBanner?: boolean;
  bannerText?: string;
  floatingHighlight?: "shelter" | "medical" | "aircraft" | "fhir" | "navigation" | null;
}

// LC1 的真實 UI chrome 外殼重現（top toolbar + floating buttons）
// 覆蓋在地圖/建築 scene 上、讓觀眾看到實際產品介面
export const AppChrome: React.FC<AppChromeProps> = ({
  activeTab = "all",
  showBanner = true,
  bannerText = "Open Data · Hospitals (Wikidata) + Shelters (Taipei + New Taipei + Taoyuan) · 12,613 points",
  floatingHighlight = null,
}) => {
  const tab = (key: string, icon: string, label: string) => {
    const active = key === activeTab;
    return (
      <div
        style={{
          display: "flex",
          alignItems: "center",
          gap: 8,
          padding: "10px 20px",
          background: active ? COLORS.blue : "rgba(255,255,255,0.95)",
          color: active ? "white" : COLORS.dark,
          borderRadius: 24,
          fontSize: 18,
          fontWeight: 600,
          boxShadow: active ? "0 4px 16px rgba(26,115,232,0.35)" : "0 2px 8px rgba(0,0,0,0.08)",
        }}
      >
        <span>{icon}</span>
        <span>{label}</span>
      </div>
    );
  };

  const floatBtn = (icon: string, highlight: string) => {
    const on = floatingHighlight === highlight;
    return (
      <div
        style={{
          width: 48,
          height: 48,
          borderRadius: 12,
          background: on ? COLORS.blue : "rgba(255,255,255,0.95)",
          color: on ? "white" : COLORS.dark,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          fontSize: 22,
          boxShadow: on ? "0 6px 20px rgba(26,115,232,0.45)" : "0 2px 8px rgba(0,0,0,0.12)",
          border: on ? "none" : "1px solid rgba(0,0,0,0.05)",
        }}
      >
        {icon}
      </div>
    );
  };

  return (
    <AbsoluteFill style={{ pointerEvents: "none" }}>
      {/* ===== TOP TOOLBAR ===== */}
      <div
        style={{
          position: "absolute",
          top: 24,
          left: 0,
          right: 0,
          display: "flex",
          justifyContent: "center",
          gap: 16,
          flexDirection: "column",
          alignItems: "center",
        }}
      >
        {/* Search + hamburger */}
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
            background: "rgba(255,255,255,0.97)",
            borderRadius: 28,
            padding: "10px 20px",
            boxShadow: "0 4px 24px rgba(0,0,0,0.12)",
            minWidth: 520,
          }}
        >
          <div style={{ fontSize: 20, color: COLORS.gray }}>☰</div>
          <div style={{ fontSize: 18, color: COLORS.gray, flex: 1 }}>
            Search places, hospitals, shelters…
          </div>
          <div style={{ fontSize: 20, color: COLORS.gray }}>✕</div>
        </div>

        {/* Open Data banner */}
        {showBanner && (
          <div
            style={{
              background: COLORS.green,
              color: "white",
              padding: "8px 18px",
              borderRadius: 16,
              fontSize: 15,
              fontWeight: 600,
            }}
          >
            {bannerText}
          </div>
        )}

        {/* All / Medical / Shelter chips */}
        <div style={{ display: "flex", gap: 8 }}>
          {tab("all", "🧭", "All")}
          {tab("medical", "🏥", "Medical")}
          {tab("shelter", "🏠", "Shelter")}
        </div>
      </div>

      {/* ===== RIGHT FLOATING BUTTONS ===== */}
      <div
        style={{
          position: "absolute",
          right: 24,
          top: "50%",
          transform: "translateY(-50%)",
          display: "flex",
          flexDirection: "column",
          gap: 8,
        }}
      >
        {floatBtn("📍", "pin")}
        {floatBtn("+", "zoomIn")}
        {floatBtn("−", "zoomOut")}
        {floatBtn("🗺️", "basemap")}
        {floatBtn("🌙", "theme")}
        {floatBtn("✈️", "aircraft")}
        {floatBtn("💊", "fhir")}
      </div>

      {/* ===== BOTTOM LEFT: scale bar ===== */}
      <div
        style={{
          position: "absolute",
          left: 24,
          bottom: 24,
          color: COLORS.dark,
          fontSize: 12,
          fontWeight: 600,
          background: "rgba(255,255,255,0.8)",
          padding: "4px 8px",
          borderRadius: 4,
        }}
      >
        100 m ━━━
      </div>

      {/* ===== BOTTOM RIGHT: attribution ===== */}
      <div
        style={{
          position: "absolute",
          right: 24,
          bottom: 24,
          color: COLORS.dark,
          fontSize: 10,
          opacity: 0.7,
          background: "rgba(255,255,255,0.8)",
          padding: "4px 8px",
          borderRadius: 4,
        }}
      >
        © OpenMapTiles · © OpenStreetMap contributors
      </div>
    </AbsoluteFill>
  );
};

// LC1 Shelter popup 重現（點 shelter marker 看到的真實 popup）
interface ShelterPopupProps {
  type: "air-raid" | "evacuation";
  name: string;
  capacity: string;
  distance?: string;
  address?: string;
  x: number;
  y: number;
}
export const ShelterPopup: React.FC<ShelterPopupProps> = ({ type, name, capacity, distance, address, x, y }) => {
  const color = type === "air-raid" ? COLORS.orange : COLORS.blueLight;
  const label = type === "air-raid" ? "🛡 Air-raid Shelter" : "🏠 Evacuation Shelter";
  const tag = type === "air-raid" ? "Underground · Steel-reinforced" : "School · Temple · Open park";

  return (
    <div
      style={{
        position: "absolute",
        left: x,
        top: y,
        transform: "translate(-50%, -100%)",
        background: "white",
        borderRadius: 14,
        padding: 0,
        boxShadow: "0 16px 48px rgba(0,0,0,0.25)",
        minWidth: 360,
        overflow: "hidden",
        pointerEvents: "none",
      }}
    >
      {/* Type pill */}
      <div
        style={{
          background: color,
          color: "white",
          padding: "8px 16px",
          fontSize: 16,
          fontWeight: 700,
          letterSpacing: "0.02em",
        }}
      >
        {label}
      </div>
      <div style={{ padding: "16px 20px" }}>
        <div style={{ fontSize: 22, fontWeight: 700, color: COLORS.dark, letterSpacing: "-0.01em" }}>{name}</div>
        <div style={{ fontSize: 13, color: COLORS.gray, marginTop: 4 }}>{tag}</div>
        <div style={{ display: "flex", gap: 20, marginTop: 14, alignItems: "flex-end" }}>
          <div>
            <div style={{ fontSize: 11, color: COLORS.gray, letterSpacing: "0.08em", textTransform: "uppercase" }}>Capacity</div>
            <div style={{ fontSize: 24, fontWeight: 800, color, lineHeight: 1 }}>{capacity}</div>
          </div>
          {distance && (
            <div>
              <div style={{ fontSize: 11, color: COLORS.gray, letterSpacing: "0.08em", textTransform: "uppercase" }}>Distance</div>
              <div style={{ fontSize: 24, fontWeight: 800, color: COLORS.dark, lineHeight: 1 }}>{distance}</div>
            </div>
          )}
        </div>
        {address && <div style={{ fontSize: 12, color: COLORS.gray, marginTop: 12 }}>{address}</div>}
      </div>
      {/* Arrow */}
      <div
        style={{
          position: "absolute",
          bottom: -10,
          left: "50%",
          transform: "translateX(-50%)",
          width: 0,
          height: 0,
          borderLeft: "10px solid transparent",
          borderRight: "10px solid transparent",
          borderTop: "10px solid white",
        }}
      />
    </div>
  );
};
