import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { COLORS } from "../timing";

interface SubtitleProps {
  line1: string;
  line2?: string;
  line3?: string;
  fadeInFrames?: number;
  color?: string;
  size?: number;
  bottom?: number;
}

export const Subtitle: React.FC<SubtitleProps> = ({
  line1,
  line2,
  line3,
  fadeInFrames = 15,
  color = COLORS.dark,
  size = 54,
  bottom = 140,
}) => {
  const frame = useCurrentFrame();
  const opacity = interpolate(frame, [0, fadeInFrames], [0, 1], {
    extrapolateRight: "clamp",
  });
  const translateY = interpolate(frame, [0, fadeInFrames], [20, 0], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", pointerEvents: "none" }}>
      <div
        style={{
          padding: `0 120px ${bottom}px`,
          textAlign: "center",
          opacity,
          transform: `translateY(${translateY}px)`,
        }}
      >
        <div style={{ fontSize: size, fontWeight: 700, color, lineHeight: 1.2, letterSpacing: "-0.01em" }}>
          {line1}
        </div>
        {line2 && (
          <div style={{ fontSize: size * 0.72, fontWeight: 500, color: COLORS.gray, marginTop: 14, lineHeight: 1.3 }}>
            {line2}
          </div>
        )}
        {line3 && (
          <div style={{ fontSize: size * 0.58, fontWeight: 400, color: COLORS.gray, marginTop: 10, lineHeight: 1.3 }}>
            {line3}
          </div>
        )}
      </div>
    </AbsoluteFill>
  );
};
