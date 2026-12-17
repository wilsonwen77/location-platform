import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS } from "../timing";

// ---------- Scene 9: Numbers (9.4s) ----------
export const Numbers: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const titleOpacity = interpolate(frame, [0, 20], [0, 1], { extrapolateRight: "clamp" });

  // 三個數字依序跳出
  const n1Scale = spring({ frame: Math.max(0, frame - 20), fps, config: { damping: 10, stiffness: 120 } });
  const n2Scale = spring({ frame: Math.max(0, frame - 90), fps, config: { damping: 10, stiffness: 120 } });
  const n3Scale = spring({ frame: Math.max(0, frame - 160), fps, config: { damping: 10, stiffness: 120 } });

  // 第 1 個數字 counting up 0 → 5983
  const n1Count = Math.floor(interpolate(frame, [20, 80], [0, 5983], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }));

  const stat = {
    display: "flex",
    flexDirection: "column" as const,
    alignItems: "center",
    textAlign: "center" as const,
  };
  const numStyle = {
    fontSize: 180,
    fontWeight: 900,
    letterSpacing: "-0.04em",
    lineHeight: 1,
  };
  const labelStyle = {
    fontSize: 28,
    fontWeight: 600,
    color: COLORS.gray,
    marginTop: 20,
    letterSpacing: "0.08em",
    textTransform: "uppercase" as const,
  };

  return (
    <AbsoluteFill style={{ background: `linear-gradient(135deg, ${COLORS.blue} 0%, ${COLORS.blueLight} 100%)` }}>
      {/* grid 背景 */}
      <AbsoluteFill style={{ opacity: 0.07 }}>
        <svg width="100%" height="100%">
          <defs>
            <pattern id="dotgrid" width="60" height="60" patternUnits="userSpaceOnUse">
              <circle cx="30" cy="30" r="2" fill="white" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill="url(#dotgrid)" />
        </svg>
      </AbsoluteFill>

      {/* 三個數字 */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "row", gap: 120 }}>
        {/* 1. shelters */}
        <div style={{ ...stat, transform: `scale(${n1Scale})` }}>
          <div style={{ ...numStyle, color: COLORS.white }}>
            {n1Count.toLocaleString()}
          </div>
          <div style={{ ...labelStyle, color: "rgba(255,255,255,0.9)" }}>Shelters Indexed</div>
        </div>
        {/* 2. 100% free */}
        <div style={{ ...stat, transform: `scale(${n2Scale})` }}>
          <div style={{ ...numStyle, color: COLORS.amber }}>
            100<span style={{ fontSize: 80 }}>%</span>
          </div>
          <div style={{ ...labelStyle, color: "rgba(255,255,255,0.9)" }}>Free · Open Source</div>
        </div>
        {/* 3. 0 ads */}
        <div style={{ ...stat, transform: `scale(${n3Scale})` }}>
          <div style={{ ...numStyle, color: COLORS.white }}>
            0<span style={{ fontSize: 80, marginLeft: 8 }}>▲</span>
          </div>
          <div style={{ ...labelStyle, color: "rgba(255,255,255,0.9)" }}>Ads · Tracking · Lock-in</div>
        </div>
      </AbsoluteFill>

      {/* 頂部標題 */}
      <AbsoluteFill style={{ justifyContent: "flex-start" }}>
        <div style={{ padding: "100px 100px", opacity: titleOpacity, textAlign: "center" }}>
          <div style={{ fontSize: 28, color: "rgba(255,255,255,0.75)", fontWeight: 600, letterSpacing: "0.2em", textTransform: "uppercase" }}>
            The Numbers
          </div>
          <div style={{ fontSize: 60, fontWeight: 800, color: COLORS.white, marginTop: 12, letterSpacing: "-0.02em" }}>
            Open Promise.
          </div>
        </div>
      </AbsoluteFill>

      {/* 底部 GitHub 徽章 */}
      <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center" }}>
        <div style={{ padding: "0 0 80px", opacity: interpolate(frame, [200, 240], [0, 1], { extrapolateRight: "clamp" }), display: "flex", gap: 24 }}>
          <div style={{ background: "rgba(255,255,255,0.18)", color: "white", padding: "14px 28px", borderRadius: 100, fontSize: 24, fontWeight: 600, backdropFilter: "blur(10px)" }}>
            🐙 GitHub · open source
          </div>
          <div style={{ background: "rgba(255,255,255,0.18)", color: "white", padding: "14px 28px", borderRadius: 100, fontSize: 24, fontWeight: 600, backdropFilter: "blur(10px)" }}>
            ⚖️ MIT License
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// ---------- Scene 10: Coming Next (3.6s) ----------
export const ComingNext: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const vrScale = spring({ frame, fps, config: { damping: 10, stiffness: 100 } });
  const textOpacity = interpolate(frame, [20, 50], [0, 1], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill style={{ background: `linear-gradient(135deg, #1a1a2e 0%, #16213e 50%, #0f3460 100%)` }}>
      {/* 粒子背景 */}
      <AbsoluteFill style={{ opacity: 0.4 }}>
        <svg width="1920" height="1080">
          {Array.from({ length: 50 }).map((_, i) => {
            const x = (i * 73 + frame * 2) % 1920;
            const y = (i * 47 + frame) % 1080;
            return <circle key={i} cx={x} cy={y} r={1 + (i % 3)} fill={COLORS.blueLight} opacity={0.3 + (i % 3) * 0.2} />;
          })}
        </svg>
      </AbsoluteFill>

      {/* 大 VR 頭盔 icon */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column" }}>
        <div style={{ fontSize: 280, transform: `scale(${vrScale})`, filter: "drop-shadow(0 30px 80px rgba(66,133,244,0.5))" }}>
          🥽
        </div>
        {/* 360° 分割畫面 hint */}
        <div style={{ display: "flex", gap: 16, marginTop: 40, opacity: interpolate(frame, [30, 60], [0, 0.85], { extrapolateRight: "clamp" }) }}>
          {[1, 2, 3, 4].map((i) => (
            <div
              key={i}
              style={{
                width: 120,
                height: 80,
                background: `linear-gradient(${i * 90}deg, ${COLORS.blue}, ${COLORS.blueLight})`,
                borderRadius: 8,
                border: `2px solid rgba(255,255,255,0.3)`,
              }}
            />
          ))}
        </div>
      </AbsoluteFill>

      {/* 標題 */}
      <AbsoluteFill style={{ justifyContent: "flex-start" }}>
        <div style={{ padding: "100px 100px", textAlign: "center", opacity: textOpacity }}>
          <div style={{ fontSize: 28, color: COLORS.amber, fontWeight: 700, letterSpacing: "0.25em", textTransform: "uppercase" }}>
            Coming Next
          </div>
          <div style={{ fontSize: 86, fontWeight: 800, color: COLORS.white, marginTop: 20, letterSpacing: "-0.02em" }}>
            Street-View <span style={{ color: COLORS.amber }}>VR</span> Reconnaissance
          </div>
        </div>
      </AbsoluteFill>

      {/* 底部 Q1 2027 */}
      <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center" }}>
        <div style={{ padding: "0 0 80px", opacity: textOpacity }}>
          <div style={{ fontSize: 48, fontWeight: 800, color: COLORS.white, letterSpacing: "0.1em" }}>
            Q1 2027
          </div>
          <div style={{ fontSize: 22, color: "rgba(255,255,255,0.6)", marginTop: 8, textAlign: "center", letterSpacing: "0.1em" }}>
            Mapillary · 360° panorama
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// ---------- Scene 11: CTA (4.7s) ----------
export const CTA: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const logoScale = spring({ frame, fps, config: { damping: 12, stiffness: 100 } });
  const urlOpacity = interpolate(frame, [20, 50], [0, 1], { extrapolateRight: "clamp" });
  const taglineOpacity = interpolate(frame, [50, 90], [0, 1], { extrapolateRight: "clamp" });

  // 最後 1 秒淡出
  const fadeOut = interpolate(frame, [120, 141], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });

  return (
    <AbsoluteFill style={{ background: `linear-gradient(135deg, ${COLORS.blue} 0%, ${COLORS.blueLight} 100%)`, opacity: fadeOut }}>
      {/* 中央 LC1 + URL */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column" }}>
        <div
          style={{
            fontSize: 260,
            fontWeight: 900,
            color: COLORS.white,
            letterSpacing: "-0.04em",
            transform: `scale(${logoScale})`,
            textShadow: "0 12px 60px rgba(0,0,0,0.3)",
          }}
        >
          LC1
        </div>

        <div
          style={{
            fontSize: 72,
            fontWeight: 700,
            color: COLORS.white,
            marginTop: -20,
            letterSpacing: "0.02em",
            opacity: urlOpacity,
            background: "rgba(255,255,255,0.15)",
            backdropFilter: "blur(16px)",
            padding: "20px 56px",
            borderRadius: 100,
            border: "2px solid rgba(255,255,255,0.3)",
          }}
        >
          lc1.360port.top
        </div>

        <div
          style={{
            fontSize: 36,
            fontWeight: 500,
            color: "rgba(255,255,255,0.92)",
            marginTop: 50,
            fontStyle: "italic",
            letterSpacing: "0.03em",
            opacity: taglineOpacity,
          }}
        >
          One map, every scenario.
        </div>
      </AbsoluteFill>

      {/* 底部徽章 */}
      <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center" }}>
        <div style={{ padding: "0 0 60px", display: "flex", gap: 20, opacity: taglineOpacity }}>
          <div style={{ fontSize: 22, color: COLORS.white, opacity: 0.85 }}>
            Open Source · MIT License · Built in 🇹🇼 Taiwan
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
