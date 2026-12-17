// LC1 Intro — 時間軸常數（fps=30、總長 68.7s = 2061 幀）
export const FPS = 30;
export const WIDTH = 1920;
export const HEIGHT = 1080;

export const COLORS = {
  blue: "#1a73e8",
  blueLight: "#4285f4",
  blueBg: "#e8f0fe",
  dark: "#202124",
  gray: "#5f6368",
  grayLight: "#dadce0",
  white: "#ffffff",
  red: "#ea4335",
  amber: "#fbbc04",
  green: "#34a853",
  orange: "#ff6b35",
  purple: "#a142f4",
} as const;

// 每個 scene 的 [start, duration] 幀數（整合 0.3s=9f 間隔）
export const SCENES = {
  coldOpen:          { start: 0,    duration: 120 },  // 0-4s
  hook:              { start: 120,  duration: 171 },  // 4-9.7s
  fiveScenarios:     { start: 291,  duration: 390 },  // 9.7-22.7s
  feature3D:         { start: 681,  duration: 177 },  // 22.7-28.6s
  featureAirspace:   { start: 858,  duration: 186 },  // 28.6-34.8s
  featureNavigation: { start: 1044, duration: 153 },  // 34.8-39.9s
  featureShelter:    { start: 1197, duration: 153 },  // 39.9-45.0s
  featureFHIR:       { start: 1350, duration: 180 },  // 45.0-51.0s
  numbers:           { start: 1530, duration: 282 },  // 51.0-60.4s
  comingNext:        { start: 1812, duration: 108 },  // 60.4-64.0s
  cta:               { start: 1920, duration: 141 },  // 64.0-68.7s
} as const;

export const TOTAL_FRAMES = 2061;
export const TOTAL_SECONDS = TOTAL_FRAMES / FPS; // 68.7s
