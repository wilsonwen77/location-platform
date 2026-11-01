export const sceneCodes = ["hospital", "long_term_care", "factory", "office", "campus", "civil_defense"] as const;
export type SceneCode = typeof sceneCodes[number];

export type SceneConfig = {
  code: SceneCode;
  label: string;
  description: string;
  primaryUsers: string[];
  workflows: string[];
  safetyFocus: string;
  enabledPanels: string[];
  featureFlags: { navigation: boolean; safety: boolean; inventory: boolean; civilDefense: boolean };
};

const configs: Record<SceneCode, SceneConfig> = {
  hospital: { code: "hospital", label: "醫院", description: "管理病人、醫護人員、病房與醫療設備的位置。", primaryUsers: ["醫護人員", "行政人員", "設備管理員"], workflows: ["病人與設備定位", "院內導航", "SOS 與安全事件", "醫療設備清點"], safetyFocus: "病人安全、設備遺失、緊急事件", enabledPanels: ["map", "navigation", "safety", "patients"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  long_term_care: { code: "long_term_care", label: "長照機構", description: "協助照顧長者、照護人員、家屬與房間安全管理。", primaryUsers: ["照護人員", "護理人員", "家屬", "機構管理員"], workflows: ["長者位置查看", "走失與久待提醒", "SOS 求助", "家屬查詢與交接"], safetyFocus: "跌倒疑似、走失、久待、SOS", enabledPanels: ["map", "safety", "residents", "family"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  factory: { code: "factory", label: "工廠", description: "管理廠區人員、設備、危險區域與班別交接。", primaryUsers: ["廠務主管", "現場主管", "設備管理員", "保全"], workflows: ["設備定位", "危險區域告警", "資產歸位清點", "早晚班交接"], safetyFocus: "危險區域、設備異常、人員安全", enabledPanels: ["map", "navigation", "inventory", "handover"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  office: { code: "office", label: "辦公室", description: "提供員工、會員、會議區與辦公設備的日常管理。", primaryUsers: ["行政人員", "總務", "IT 管理員", "員工"], workflows: ["人員與會議區導航", "設備借用", "資產清點", "訪客與會員管理"], safetyFocus: "設備遺失、訪客管理、緊急疏散", enabledPanels: ["map", "assets", "members", "inventory"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  campus: { code: "campus", label: "園區", description: "管理多棟大樓、道路、樓層、人員、設備與跨單位交接。", primaryUsers: ["園區管理員", "各棟大樓管理員", "保全", "設備維運人員"], workflows: ["跨大樓導航", "人員與資產定位", "設備歸位清點", "班別與單位交接"], safetyFocus: "跨大樓告警、園區疏散、設備與人員安全", enabledPanels: ["map", "navigation", "assets", "handover"], featureFlags: { navigation: true, safety: true, inventory: true, civilDefense: false } },
  civil_defense: { code: "civil_defense", label: "民防地圖", description: "提供空域、避難資源、風險與民防應變決策支援。", primaryUsers: ["指揮中心", "民防人員", "政府機關", "應變團隊"], workflows: ["空域監測", "避難所查找", "災害風險分析", "疏散與資源配置"], safetyFocus: "資料來源可信度、避難資源、應變協作", enabledPanels: ["map", "airspace", "risk", "resources"], featureFlags: { navigation: true, safety: true, inventory: false, civilDefense: true } },
};

export function getSceneConfig(code: SceneCode): SceneConfig {
  return { ...configs[code], primaryUsers: [...configs[code].primaryUsers], workflows: [...configs[code].workflows], enabledPanels: [...configs[code].enabledPanels], featureFlags: { ...configs[code].featureFlags } };
}

export function listSceneConfigs(): SceneConfig[] { return sceneCodes.map(getSceneConfig); }
