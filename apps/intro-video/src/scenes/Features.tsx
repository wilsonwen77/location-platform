import { AbsoluteFill, Img, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS } from "../timing";
import { ShelterPopup } from "../components/AppChrome";

// 共用：真實截圖 + Ken Burns 背景
const RealUIBackground: React.FC<{ src: string; duration: number; scaleFrom?: number; scaleTo?: number; panX?: number; opacity?: number }> = ({
  src,
  duration,
  scaleFrom = 1.0,
  scaleTo = 1.08,
  panX = -40,
  opacity = 1,
}) => {
  const frame = useCurrentFrame();
  const scale = interpolate(frame, [0, duration], [scaleFrom, scaleTo], { extrapolateRight: "clamp" });
  const tx = interpolate(frame, [0, duration], [0, panX], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill
      style={{
        transform: `scale(${scale}) translateX(${tx}px)`,
        transformOrigin: "60% 40%",
        opacity,
      }}
    >
      <Img src={staticFile(src)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
    </AbsoluteFill>
  );
};

// 共用：頂部黑色漸變（讓標題可讀）
const TopDarken: React.FC<{ opacity?: number }> = ({ opacity = 0.55 }) => (
  <AbsoluteFill
    style={{
      background: `linear-gradient(180deg, rgba(0,0,0,${opacity}) 0%, rgba(0,0,0,${opacity * 0.4}) 30%, rgba(0,0,0,0) 55%)`,
    }}
  />
);

// 共用：底部黑色漸變
const BottomDarken: React.FC = () => (
  <AbsoluteFill
    style={{
      background: `linear-gradient(0deg, rgba(0,0,0,0.5) 0%, rgba(0,0,0,0) 30%)`,
    }}
  />
);

// 共用：場景標題
const SceneTitle: React.FC<{ label: string; main: React.ReactNode; accentColor?: string }> = ({ label, main, accentColor = "#8ab4f8" }) => {
  const frame = useCurrentFrame();
  const titleOpacity = interpolate(frame, [0, 20], [0, 1], { extrapolateRight: "clamp" });
  const titleY = interpolate(frame, [0, 20], [40, 0], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill style={{ justifyContent: "flex-start" }}>
      <div style={{ padding: "100px 100px", opacity: titleOpacity, transform: `translateY(${titleY}px)` }}>
        <div
          style={{
            fontSize: 26,
            color: accentColor,
            fontWeight: 700,
            letterSpacing: "0.15em",
            textTransform: "uppercase",
            marginBottom: 12,
            textShadow: "0 2px 8px rgba(0,0,0,0.5)",
          }}
        >
          {label}
        </div>
        <div
          style={{
            fontSize: 86,
            fontWeight: 800,
            color: "white",
            letterSpacing: "-0.02em",
            textShadow: "0 4px 20px rgba(0,0,0,0.6)",
            lineHeight: 1.1,
          }}
        >
          {main}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// 共用：右下 chip
const RightTag: React.FC<{ bg: string; text: string }> = ({ bg, text }) => (
  <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "flex-end" }}>
    <div style={{ padding: "0 60px 60px" }}>
      <div
        style={{
          background: bg,
          color: "white",
          padding: "12px 24px",
          borderRadius: 24,
          fontSize: 22,
          fontWeight: 700,
          boxShadow: "0 8px 24px rgba(0,0,0,0.3)",
        }}
      >
        {text}
      </div>
    </div>
  </AbsoluteFill>
);

// ---------- Scene 4: Feature 1 — 3D Buildings (5.9s / 177f) ----------
export const Feature3D: React.FC = () => {
  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <RealUIBackground src="screenshots/01-map-3d-default.png" duration={177} scaleFrom={1.0} scaleTo={1.1} panX={-60} />
      <TopDarken opacity={0.5} />
      <SceneTitle
        label="Feature 01 · Real-time Visualization"
        main={<>3D Buildings. <span style={{ color: "#fbbc04" }}>Cinematic 85°</span> camera.</>}
        accentColor="#8ab4f8"
      />
      <RightTag bg="rgba(26,115,232,0.92)" text="WebGL · 60 FPS · MapLibre GL · OpenMapTiles" />
    </AbsoluteFill>
  );
};

// ---------- Scene 5: Feature 2 — Airspace (6.2s / 186f) ----------
export const FeatureAirspace: React.FC = () => {
  const frame = useCurrentFrame();

  // 20 架飛機動畫（在真實地圖底圖上方飛）
  const flights = Array.from({ length: 24 }, (_, i) => ({
    startX: -100 + i * 90,
    startY: 100 + ((i * 47) % 700),
    speed: 1.2 + (i % 5) * 0.5,
    heading: 20 + (i * 17) % 180,
    callsign: `${["CAL", "CI", "BR", "JL", "KE", "SQ"][i % 6]}${100 + i}`,
  }));

  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {/* 真 3D 地圖背景（稍暗、突出飛機）*/}
      <RealUIBackground src="screenshots/01-map-3d-default.png" duration={186} scaleFrom={1.05} scaleTo={1.0} panX={0} opacity={0.75} />
      {/* 藍調覆蓋（空域感） */}
      <AbsoluteFill style={{ background: "linear-gradient(180deg, rgba(10,25,41,0.55) 0%, rgba(26,40,71,0.45) 100%)" }} />

      {/* 雷達掃描圈 */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        {[1, 2, 3].map((r) => (
          <div
            key={r}
            style={{
              position: "absolute",
              width: 420 * r,
              height: 420 * r,
              borderRadius: "50%",
              border: "1px solid rgba(66,133,244,0.35)",
            }}
          />
        ))}
        <div
          style={{
            position: "absolute",
            width: 1300,
            height: 1300,
            borderRadius: "50%",
            background: `conic-gradient(from ${(frame * 4) % 360}deg, rgba(66,133,244,0) 340deg, rgba(251,188,4,0.35) 360deg)`,
            opacity: 0.7,
          }}
        />
      </AbsoluteFill>

      {/* 飛機 */}
      <AbsoluteFill>
        <svg width="1920" height="1080">
          {flights.map((f, i) => {
            const x = (f.startX + frame * f.speed) % 2100;
            const y = f.startY + Math.sin(frame * 0.02 + i) * 24;
            return (
              <g key={i} transform={`translate(${x},${y}) rotate(${f.heading})`}>
                <text fontSize="32" fill="#fbbc04" textAnchor="middle">✈</text>
              </g>
            );
          })}
        </svg>
      </AbsoluteFill>

      {/* 中央 popup CAL123 */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        <div
          style={{
            background: "rgba(255,255,255,0.97)",
            borderRadius: 16,
            padding: "24px 36px",
            boxShadow: "0 20px 60px rgba(0,0,0,0.5)",
            opacity: interpolate(frame, [30, 60], [0, 1], { extrapolateRight: "clamp" }),
            transform: `translateY(${interpolate(frame, [30, 60], [20, 0], { extrapolateRight: "clamp" })}px)`,
          }}
        >
          <div style={{ fontSize: 20, color: COLORS.gray, fontWeight: 700, letterSpacing: "0.1em" }}>CAL123 · B773 · CHINA AIRLINES</div>
          <div style={{ display: "flex", gap: 32, marginTop: 14 }}>
            <div>
              <div style={{ fontSize: 14, color: COLORS.gray }}>ALTITUDE</div>
              <div style={{ fontSize: 32, fontWeight: 800, color: COLORS.dark }}>38,000<span style={{ fontSize: 18, color: COLORS.gray, marginLeft: 4 }}>ft</span></div>
            </div>
            <div>
              <div style={{ fontSize: 14, color: COLORS.gray }}>SPEED</div>
              <div style={{ fontSize: 32, fontWeight: 800, color: COLORS.dark }}>485<span style={{ fontSize: 18, color: COLORS.gray, marginLeft: 4 }}>kt</span></div>
            </div>
            <div>
              <div style={{ fontSize: 14, color: COLORS.gray }}>HEADING</div>
              <div style={{ fontSize: 32, fontWeight: 800, color: COLORS.dark }}>N<span style={{ fontSize: 18, color: COLORS.gray, marginLeft: 4 }}>015°</span></div>
            </div>
          </div>
        </div>
      </AbsoluteFill>

      <TopDarken opacity={0.6} />
      <SceneTitle
        label="Feature 02 · Live Airspace Awareness"
        main={<>Live aircraft. <span style={{ color: "#fbbc04" }}>Tracked in real time.</span></>}
        accentColor="#fbbc04"
      />
      <RightTag bg="rgba(251,188,4,0.95)" text="OpenSky Network · Updated every 15s" />
    </AbsoluteFill>
  );
};

// ---------- Scene 6: Feature 3 — Voice Navigation (5.1s / 153f) ----------
export const FeatureNavigation: React.FC = () => {
  const frame = useCurrentFrame();

  const routeProgress = interpolate(frame, [20, 100], [0, 1], { extrapolateRight: "clamp" });
  const warnOpacity = interpolate(frame, [90, 110], [0, 1], { extrapolateRight: "clamp" });

  const routePath = "M 380 850 Q 600 700 700 550 T 900 350 Q 1100 300 1300 200";

  return (
    <AbsoluteFill style={{ background: "#000" }}>
      <RealUIBackground src="screenshots/01-map-3d-default.png" duration={153} scaleFrom={1.0} scaleTo={1.05} panX={-30} opacity={0.9} />
      <AbsoluteFill style={{ background: "linear-gradient(135deg, rgba(227,242,253,0.25) 0%, rgba(26,115,232,0.15) 100%)" }} />

      <AbsoluteFill>
        <svg width="1920" height="1080">
          <path d={routePath} fill="none" stroke="#1565c0" strokeWidth="22" strokeLinecap="round" strokeDasharray="2000" strokeDashoffset={interpolate(routeProgress, [0, 1], [2000, 0])} opacity="0.95" />
          <path d={routePath} fill="none" stroke="#4fc3f7" strokeWidth="14" strokeLinecap="round" strokeDasharray="2000" strokeDashoffset={interpolate(routeProgress, [0, 1], [2000, 0])} />
          <circle cx="380" cy="850" r="28" fill={COLORS.blue} stroke="white" strokeWidth="6" />
          <text x="380" y="862" textAnchor="middle" fill="white" fontSize="28" fontWeight="800">A</text>
          <circle cx="1300" cy="200" r="32" fill={COLORS.orange} stroke="white" strokeWidth="6" opacity={routeProgress} />
          <text x="1300" y="214" textAnchor="middle" fontSize="32">🛡</text>
        </svg>
      </AbsoluteFill>

      {/* Rerouting 警告 */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        <div
          style={{
            background: COLORS.red,
            color: "white",
            padding: "22px 52px",
            borderRadius: 60,
            fontSize: 42,
            fontWeight: 800,
            opacity: warnOpacity,
            boxShadow: "0 16px 50px rgba(234,67,53,0.6)",
            display: "flex",
            alignItems: "center",
            gap: 20,
          }}
        >
          🔊 <span>Rerouting.</span>
          <svg width="80" height="40" style={{ marginLeft: 8 }}>
            {[0, 1, 2, 3, 4].map((i) => {
              const h = 12 + Math.abs(Math.sin((frame + i * 10) * 0.2)) * 24;
              return <rect key={i} x={i * 16 + 4} y={20 - h / 2} width="8" height={h} fill="white" rx="2" />;
            })}
          </svg>
        </div>
      </AbsoluteFill>

      <TopDarken opacity={0.45} />
      <SceneTitle
        label="Feature 03 · Voice-Guided Rerouting"
        main={<>Reroutes <span style={{ color: "#ff8a65" }}>automatically</span>.</>}
        accentColor="#8ab4f8"
      />
      <RightTag bg="rgba(21,101,192,0.95)" text="OSRM · zh-TW + en · Off-path auto-detect" />
    </AbsoluteFill>
  );
};

// ---------- Scene 7: Feature 4 — Shelter Classification (5.1s / 153f) ----------
export const FeatureShelter: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const popup1 = interpolate(frame, [20, 50], [0, 1], { extrapolateRight: "clamp" });
  const popup2 = interpolate(frame, [60, 90], [0, 1], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {/* 真實 Shelter tab 截圖（橘色避難所高亮狀態） */}
      <RealUIBackground src="screenshots/02-shelter-tab.png" duration={153} scaleFrom={1.0} scaleTo={1.06} panX={-20} />
      <TopDarken opacity={0.4} />

      {/* 兩個真實 Shelter popup */}
      <AbsoluteFill style={{ opacity: popup1 }}>
        <ShelterPopup
          type="air-raid"
          name="Taipei 101 B5 Underground"
          capacity="3,200"
          distance="180 m"
          address="Xinyi Road Sec. 5, No. 7"
          x={480}
          y={720}
        />
      </AbsoluteFill>
      <AbsoluteFill style={{ opacity: popup2 }}>
        <ShelterPopup
          type="evacuation"
          name="Zhongshan Junior High"
          capacity="1,800"
          distance="420 m"
          address="Zhongshan District, Longjiang Rd."
          x={1420}
          y={720}
        />
      </AbsoluteFill>

      <SceneTitle
        label="Feature 04 · Shelter Intelligence"
        main={<>Classified. <span style={{ color: "#fbbc04" }}>Indexed.</span> Instantly.</>}
        accentColor="#ffb74d"
      />
      <RightTag bg="rgba(255,107,53,0.95)" text="5,983 air-raid + 18,000+ evacuation" />
    </AbsoluteFill>
  );
};

// ---------- Scene 8: Feature 5 — FHIR R4 (6s / 180f) ----------
export const FeatureFHIR: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const bundleScale = spring({ frame: Math.max(0, frame - 30), fps, config: { damping: 10 } });
  const flyProgress = interpolate(frame, [50, 130], [0, 1], { extrapolateRight: "clamp" });

  const targets = [
    { icon: "🏥", label: "Hospitals", tx: -520, ty: 180 },
    { icon: "🚔", label: "Police", tx: 0, ty: 320 },
    { icon: "🚁", label: "Military HQ", tx: 520, ty: 180 },
  ];

  return (
    <AbsoluteFill style={{ background: "#000" }}>
      {/* 真實 Medical tab 截圖（醫院圖層高亮） */}
      <RealUIBackground src="screenshots/03-medical-tab.png" duration={180} scaleFrom={1.0} scaleTo={1.08} panX={30} opacity={0.75} />
      <AbsoluteFill style={{ background: "linear-gradient(135deg, rgba(241,248,255,0.4) 0%, rgba(232,245,233,0.3) 100%)" }} />

      {/* 中央 Bundle 卡片 */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        <div
          style={{
            background: "white",
            borderRadius: 24,
            padding: "40px 56px",
            boxShadow: "0 30px 80px rgba(0,0,0,0.3)",
            transform: `scale(${bundleScale})`,
            opacity: 1 - flyProgress * 0.4,
          }}
        >
          <div style={{ fontSize: 20, color: COLORS.green, fontWeight: 800, letterSpacing: "0.15em" }}>HL7 FHIR R4</div>
          <div style={{ fontSize: 56, fontWeight: 900, color: COLORS.dark, marginTop: 12, fontFamily: "monospace" }}>
            Bundle.json
          </div>
          <div style={{ fontSize: 22, color: COLORS.gray, marginTop: 8, fontFamily: "monospace" }}>
            5,983 Location resources
          </div>
        </div>
      </AbsoluteFill>

      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        {targets.map((t, i) => (
          <div
            key={i}
            style={{
              position: "absolute",
              transform: `translate(${t.tx}px, ${t.ty}px)`,
              textAlign: "center",
              opacity: interpolate(frame, [80, 110], [0, 1], { extrapolateRight: "clamp" }),
            }}
          >
            <div style={{ fontSize: 120, filter: "drop-shadow(0 12px 24px rgba(0,0,0,0.25))" }}>{t.icon}</div>
            <div style={{ fontSize: 28, fontWeight: 800, color: "white", marginTop: 8, textShadow: "0 2px 8px rgba(0,0,0,0.6)" }}>{t.label}</div>
          </div>
        ))}
      </AbsoluteFill>

      <AbsoluteFill>
        <svg width="1920" height="1080">
          {targets.map((t, i) => (
            <line
              key={i}
              x1="960"
              y1="540"
              x2={960 + t.tx}
              y2={540 + t.ty}
              stroke={COLORS.green}
              strokeWidth="5"
              strokeDasharray="12 10"
              opacity={interpolate(frame, [70, 100], [0, 0.6], { extrapolateRight: "clamp" })}
            />
          ))}
        </svg>
      </AbsoluteFill>

      <TopDarken opacity={0.5} />
      <SceneTitle
        label="Feature 05 · FHIR R4 Hospital Bridge"
        main={<>One click. <span style={{ color: "#81c784" }}>Any hospital.</span></>}
        accentColor="#81c784"
      />
      <RightTag bg="rgba(52,168,83,0.95)" text="HL7 FHIR R4 · Built-in validator" />
    </AbsoluteFill>
  );
};
