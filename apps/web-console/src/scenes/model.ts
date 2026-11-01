export const sceneCodes = ["hospital", "long_term_care", "factory", "office", "campus", "civil_defense"] as const;
export type SceneCode = typeof sceneCodes[number];

export type SceneConfig = {
  code: SceneCode;
  label: string;
  enabledPanels: string[];
  featureFlags: { navigation: boolean; safety: boolean; inventory: boolean; civilDefense: boolean };
};

const configs: Record<SceneCode, SceneConfig> = {
  hospital: { code: "hospital", label: "醫院", enabledPanels: ["map", "navigation", "safety", "patients"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  long_term_care: { code: "long_term_care", label: "長照機構", enabledPanels: ["map", "safety", "residents", "family"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  factory: { code: "factory", label: "工廠", enabledPanels: ["map", "navigation", "inventory", "handover"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  office: { code: "office", label: "辦公室", enabledPanels: ["map", "assets", "members", "inventory"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  campus: { code: "campus", label: "園區", enabledPanels: ["map", "navigation", "assets", "handover"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  civil_defense: { code: "civil_defense", label: "民防地圖", enabledPanels: ["map", "airspace", "risk", "resources"], featureFlags: { navigation: true, safety: true, inventory: false, civilDefense: true } },
};

export function getSceneConfig(code: SceneCode): SceneConfig {
  return { ...configs[code], enabledPanels: [...configs[code].enabledPanels], featureFlags: { ...configs[code].featureFlags } };
}

export function listSceneConfigs(): SceneConfig[] { return sceneCodes.map(getSceneConfig); }
