import { AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { COLORS } from "../timing";
import { Subtitle } from "../components/Subtitle";

// ---------- Scene 1: Cold Open (4s) ----------
export const ColdOpen: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  // 心跳脈動：每 1.2s 一次
  const heartbeat = Math.sin((frame / fps) * (2 * Math.PI / 1.2)) * 0.5 + 0.5;

  // 台灣輪廓淡入（0-1.5s）
  const taiwanOpacity = interpolate(frame, [0, 45], [0, 1], { extrapolateRight: "clamp" });

  // 五城市脈動點（2s 後登場）
  const citiesOpacity = interpolate(frame, [60, 90], [0, 1], { extrapolateRight: "clamp" });

  // 字幕 2.8s 後出現
  const textOpacity = interpolate(frame, [84, 110], [0, 1], { extrapolateRight: "clamp" });

  const bgPulse = interpolate(heartbeat, [0, 1], [0.95, 1.05]);

  // 五城市（經緯度轉 SVG viewBox 內的 x,y）
  const cities = [
    { name: "Taipei",  x: 420, y: 150 },
    { name: "Taoyuan", x: 395, y: 180 },
    { name: "Taichung",x: 360, y: 290 },
    { name: "Hualien", x: 440, y: 310 },
    { name: "Kaohsiung",x: 335, y: 460 },
  ];

  return (
    <AbsoluteFill style={{ background: `radial-gradient(ellipse at center, #0a1929 0%, #000 70%)` }}>
      {/* 心跳脈動徑向 gradient */}
      <AbsoluteFill
        style={{
          background: `radial-gradient(ellipse at center, rgba(234,67,53,${0.1 + heartbeat * 0.15}) 0%, transparent 60%)`,
          transform: `scale(${bgPulse})`,
        }}
      />
      {/* 台灣輪廓 SVG */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        <svg
          width="720"
          height="720"
          viewBox="0 0 800 700"
          style={{ opacity: taiwanOpacity }}
        >
          {/* 台灣簡化輪廓（approx shape） */}
          <path
            d="M 380 90
               Q 420 110 435 160
               Q 450 200 455 250
               Q 455 300 445 350
               Q 435 400 420 440
               Q 400 480 370 510
               Q 340 530 320 500
               Q 310 450 320 400
               Q 325 350 330 300
               Q 335 250 350 200
               Q 365 150 380 90 Z"
            fill="none"
            stroke={COLORS.blue}
            strokeWidth="3"
            strokeDasharray="1200"
            strokeDashoffset={interpolate(frame, [0, 60], [1200, 0], { extrapolateRight: "clamp" })}
          />
          {/* 五城市脈動點 */}
          {cities.map((c, i) => {
            const delay = i * 6;
            const pulse = interpolate(
              (frame - 60 - delay) % 45,
              [0, 20, 45],
              [0.4, 1, 0.4],
              { extrapolateLeft: "clamp", extrapolateRight: "clamp" }
            );
            return (
              <g key={c.name} opacity={citiesOpacity}>
                <circle cx={c.x} cy={c.y} r={10 + pulse * 10} fill={COLORS.red} opacity={pulse * 0.5} />
                <circle cx={c.x} cy={c.y} r={5} fill={COLORS.red} />
              </g>
            );
          })}
        </svg>
      </AbsoluteFill>

      {/* 字幕三行 */}
      <AbsoluteFill style={{ justifyContent: "flex-end", opacity: textOpacity }}>
        <div style={{ textAlign: "center", padding: "0 100px 180px", color: COLORS.white }}>
          <div style={{ fontSize: 52, fontWeight: 700, letterSpacing: "-0.01em" }}>
            2,300 earthquakes a year.
          </div>
          <div style={{ fontSize: 44, fontWeight: 500, marginTop: 10, opacity: 0.85 }}>
            23 million people.
          </div>
          <div style={{ fontSize: 52, fontWeight: 700, marginTop: 14, color: COLORS.blueLight }}>
            One map.
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// ---------- Scene 2: Hook (5.7s) ----------
export const Hook: React.FC = () => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();

  const logoScale = spring({ frame, fps, config: { damping: 12, stiffness: 100 } });
  const logoY = interpolate(frame, [0, 30], [50, 0], { extrapolateRight: "clamp" });

  return (
    <AbsoluteFill style={{ background: `linear-gradient(135deg, ${COLORS.blue} 0%, ${COLORS.blueLight} 100%)` }}>
      {/* 背景斜紋裝飾 */}
      <AbsoluteFill style={{ opacity: 0.08 }}>
        <svg width="100%" height="100%">
          <defs>
            <pattern id="grid" width="80" height="80" patternUnits="userSpaceOnUse">
              <path d="M 80 0 L 0 0 0 80" fill="none" stroke="white" strokeWidth="1" />
            </pattern>
          </defs>
          <rect width="100%" height="100%" fill="url(#grid)" />
        </svg>
      </AbsoluteFill>

      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column" }}>
        <div
          style={{
            fontSize: 220,
            fontWeight: 900,
            color: COLORS.white,
            letterSpacing: "-0.04em",
            transform: `scale(${logoScale}) translateY(${logoY}px)`,
            textShadow: "0 8px 40px rgba(0,0,0,0.3)",
          }}
        >
          LC1
        </div>
        <div
          style={{
            fontSize: 42,
            fontWeight: 500,
            color: COLORS.white,
            marginTop: -20,
            opacity: interpolate(frame, [20, 50], [0, 0.95], { extrapolateRight: "clamp" }),
            letterSpacing: "0.02em",
          }}
        >
          Taiwan's Open Emergency Map
        </div>
        <div
          style={{
            fontSize: 28,
            fontWeight: 400,
            color: COLORS.white,
            marginTop: 60,
            opacity: interpolate(frame, [60, 100], [0, 0.85], { extrapolateRight: "clamp" }),
            fontStyle: "italic",
            letterSpacing: "0.03em",
          }}
        >
          From daily life to disaster. From evacuation to coordination.
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

// ---------- Scene 3: Five Scenarios (13s) ----------
const SCENARIOS = [
  { icon: "🌋", title: "Earthquake",      subtitle: "within 90 seconds",      color: "#ea4335", bg: "#fef7f0" },
  { icon: "🛡️", title: "Air-raid",        subtitle: "know every shelter",      color: "#ff6b35", bg: "#fff4e6" },
  { icon: "🌀", title: "Typhoon",         subtitle: "reroute in real time",    color: "#4285f4", bg: "#e8f0fe" },
  { icon: "🚑", title: "Civil-police link",subtitle: "FHIR interoperable",     color: "#34a853", bg: "#e6f4ea" },
  { icon: "🪖", title: "Civil-military",  subtitle: "open coordination",       color: "#5f6368", bg: "#f1f3f4" },
];

export const FiveScenarios: React.FC = () => {
  const frame = useCurrentFrame();
  const sceneFrames = 78; // 每場景 2.6s * 30fps
  const currentIdx = Math.min(Math.floor(frame / sceneFrames), 4);
  const localFrame = frame - currentIdx * sceneFrames;

  const s = SCENARIOS[currentIdx];
  const entryOpacity = interpolate(localFrame, [0, 15], [0, 1], { extrapolateRight: "clamp" });
  const exitOpacity = interpolate(localFrame, [sceneFrames - 15, sceneFrames], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const opacity = Math.min(entryOpacity, exitOpacity);

  const iconScale = spring({ frame: localFrame, fps: 30, config: { damping: 10, stiffness: 120 } });
  const progress = currentIdx / 4;

  return (
    <AbsoluteFill style={{ backgroundColor: s.bg, transition: "background 0.3s" }}>
      {/* 大 icon */}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", flexDirection: "column", opacity }}>
        <div style={{ fontSize: 360, transform: `scale(${iconScale})`, filter: "drop-shadow(0 20px 60px rgba(0,0,0,0.15))" }}>
          {s.icon}
        </div>
        <div style={{ fontSize: 88, fontWeight: 800, color: s.color, marginTop: 40, letterSpacing: "-0.02em" }}>
          {s.title}
        </div>
        <div style={{ fontSize: 40, fontWeight: 500, color: COLORS.gray, marginTop: 16, fontStyle: "italic" }}>
          {s.subtitle}
        </div>
      </AbsoluteFill>

      {/* 進度條底部 */}
      <AbsoluteFill style={{ justifyContent: "flex-end" }}>
        <div style={{ padding: "0 200px 80px" }}>
          <div style={{ fontSize: 20, color: COLORS.gray, marginBottom: 12, letterSpacing: "0.1em", textTransform: "uppercase" }}>
            {currentIdx + 1} / 5 · One platform, five missions
          </div>
          <div style={{ height: 6, background: COLORS.grayLight, borderRadius: 3, overflow: "hidden" }}>
            <div
              style={{
                height: "100%",
                width: `${((currentIdx + 1) / 5) * 100}%`,
                background: s.color,
                transition: "width 0.5s",
              }}
            />
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
