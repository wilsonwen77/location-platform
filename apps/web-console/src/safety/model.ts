export const safetyEventTypes = [
  "sos", "fall_suspected", "immobility_suspected", "temperature_high",
  "temperature_low", "tamper_suspected", "battery_low", "battery_critical",
  "sensor_degraded", "device_offline", "binding_separation_suspected",
] as const;
export const safetyStatuses = ["open", "acknowledged", "in_progress", "resolved", "cancelled"] as const;
export const safetySeverities = ["info", "warning", "high", "critical"] as const;
const triggerSources = ["app_button", "hardware_button", "auto_rule", "caregiver", "api_integration", "simulator"] as const;

export type SafetyEventType = typeof safetyEventTypes[number];
export type SafetyStatus = typeof safetyStatuses[number];
export type SafetySeverity = typeof safetySeverities[number];
export type SafetyTriggerSource = typeof triggerSources[number];

export type SafetyEvent = {
  id: string;
  event_type: SafetyEventType;
  trigger_source: SafetyTriggerSource;
  severity: SafetySeverity;
  status: SafetyStatus;
  engineering_score: number | null;
  first_detected_at: string;
  server_received_at: string;
  acknowledged_at: string | null;
  aggregate_version: number;
  // 聯盟接通對象欄（PLATFORM-EVENT-SUBJECT-REF）：皆可空，舊事件回 null。
  // subject_ref=平台內資產代號（=asset_id）；external_ref=去敏的外部不透明代號（不解析真名）。
  subject_ref: string | null;
  external_ref: string | null;
  floor_id: string | null;
  zone_id: string | null;
};

// 事件處理歷史單筆（append-only 人工處理轉移），供詳情時間軸渲染。
export type SafetyTransition = {
  from_status: SafetyStatus | null;
  to_status: SafetyStatus;
  action_code: string | null;
  actor_type: string | null;
  reason_code: string | null;
  note: string | null;
  occurred_at: string;
  aggregate_version: number;
};

export type SafetyEventDetail = SafetyEvent & {
  evidence_summary: Record<string, unknown>;
  transitions: Record<string, unknown>[];
};

export type SafetyEventList = { items: SafetyEvent[]; next_cursor: string | null };
export type SafetyFilters = { siteId: string; eventType: string; status: string; cursor: string | null };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const eventTypeLabels: Record<SafetyEventType, string> = {
  sos: "SOS 求救",
  fall_suspected: "疑似跌倒",
  immobility_suspected: "疑似長時間未移動",
  temperature_high: "環境溫度偏高",
  temperature_low: "環境溫度偏低",
  tamper_suspected: "疑似拆卸或破壞",
  battery_low: "電量偏低",
  battery_critical: "電量嚴重不足",
  sensor_degraded: "感測品質下降",
  device_offline: "裝置離線",
  binding_separation_suspected: "疑似人機分離",
};
const statusLabels: Record<SafetyStatus, string> = {
  open: "尚未接案", acknowledged: "真人已確認收到", in_progress: "處理中", resolved: "已結案", cancelled: "已取消",
};
const severityLabels: Record<SafetySeverity, string> = {
  info: "資訊", warning: "注意", high: "高", critical: "緊急",
};

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}
function isDateTime(value: unknown): value is string {
  return typeof value === "string" && value.includes("T") && !Number.isNaN(Date.parse(value));
}
function isOneOf<T extends readonly string[]>(value: unknown, choices: T): value is T[number] {
  return typeof value === "string" && choices.includes(value as T[number]);
}
// 可空文字欄：缺漏／null 視為 null；若有值，型別與長度不符即拒絕（fail-closed，不把壞資料當正常）。
function optText(value: unknown, max: number, error: string): string | null {
  if (value === null || value === undefined) return null;
  if (typeof value !== "string" || value.length < 1 || value.length > max) throw new Error(error);
  return value;
}

export function normalizeSafetyEvent(value: unknown): SafetyEvent {
  if (!isRecord(value)) throw new Error("SAFETY_EVENT_CONTRACT_INVALID");
  if (
    typeof value.id !== "string" || !UUID.test(value.id)
    || !isOneOf(value.event_type, safetyEventTypes)
    || !isOneOf(value.trigger_source, triggerSources)
    || !isOneOf(value.severity, safetySeverities)
    || !isOneOf(value.status, safetyStatuses)
    || !isDateTime(value.first_detected_at)
    || !isDateTime(value.server_received_at)
    || !(value.acknowledged_at === null || isDateTime(value.acknowledged_at))
    || !(value.engineering_score === null || (typeof value.engineering_score === "number" && value.engineering_score >= 0 && value.engineering_score <= 100))
    || !Number.isInteger(value.aggregate_version) || Number(value.aggregate_version) < 1
  ) throw new Error("SAFETY_EVENT_CONTRACT_INVALID");
  return {
    ...(value as SafetyEvent),
    subject_ref: optText(value.subject_ref, 128, "SAFETY_EVENT_CONTRACT_INVALID"),
    external_ref: optText(value.external_ref, 128, "SAFETY_EVENT_CONTRACT_INVALID"),
    floor_id: optText(value.floor_id, 128, "SAFETY_EVENT_CONTRACT_INVALID"),
    zone_id: optText(value.zone_id, 128, "SAFETY_EVENT_CONTRACT_INVALID"),
  };
}

// transitions 時間軸：逐筆驗證已知鍵，壞外形直接拒絕（fail-closed），不默默丟棄或偽造。
export function normalizeSafetyTransitions(rows: Record<string, unknown>[]): SafetyTransition[] {
  return rows.map((row) => {
    if (
      !isOneOf(row.to_status, safetyStatuses)
      || !(row.from_status === null || row.from_status === undefined || isOneOf(row.from_status, safetyStatuses))
      || !isDateTime(row.occurred_at)
      || !Number.isInteger(row.aggregate_version) || Number(row.aggregate_version) < 1
    ) throw new Error("SAFETY_TRANSITION_CONTRACT_INVALID");
    return {
      from_status: (row.from_status ?? null) as SafetyStatus | null,
      to_status: row.to_status as SafetyStatus,
      action_code: optText(row.action_code, 64, "SAFETY_TRANSITION_CONTRACT_INVALID"),
      actor_type: optText(row.actor_type, 64, "SAFETY_TRANSITION_CONTRACT_INVALID"),
      reason_code: optText(row.reason_code, 128, "SAFETY_TRANSITION_CONTRACT_INVALID"),
      note: optText(row.note, 2000, "SAFETY_TRANSITION_CONTRACT_INVALID"),
      occurred_at: row.occurred_at,
      aggregate_version: Number(row.aggregate_version),
    };
  });
}

export function normalizeSafetyEventList(value: unknown): SafetyEventList {
  if (!isRecord(value) || !Array.isArray(value.items)
      || !(value.next_cursor === null || value.next_cursor === undefined || typeof value.next_cursor === "string"))
    throw new Error("SAFETY_LIST_CONTRACT_INVALID");
  return { items: value.items.map(normalizeSafetyEvent), next_cursor: value.next_cursor ?? null };
}

export function normalizeSafetyEventDetail(value: unknown): SafetyEventDetail {
  const event = normalizeSafetyEvent(value);
  if (!isRecord(value) || !isRecord(value.evidence_summary) || !Array.isArray(value.transitions)
      || !value.transitions.every(isRecord)) throw new Error("SAFETY_DETAIL_CONTRACT_INVALID");
  return { ...event, evidence_summary: value.evidence_summary, transitions: value.transitions };
}

export function eventTypeLabel(type: SafetyEventType): string { return eventTypeLabels[type]; }
export function statusLabel(status: SafetyStatus): string { return statusLabels[status]; }
export function severityLabel(severity: SafetySeverity): string { return severityLabels[severity]; }

export function safetyMeaning(event: Pick<SafetyEvent, "event_type">): string {
  if (event.event_type === "fall_suspected") return "系統偵測到可能跌倒，需要真人查看；這不是醫療診斷。";
  if (event.event_type === "temperature_high" || event.event_type === "temperature_low")
    return "這是裝置量到的環境或裝置溫度，不代表人體體溫。";
  if (event.event_type === "sos") return "伺服器已保存求救事件，不代表已經有真人接案。";
  return "這是系統提示，需要由有權限的人員依現場情況確認。";
}

// 對象顯示：優先平台資產代號；去敏原則下外部代號僅作為不透明識別，不嘗試還原真名。
export function subjectText(event: Pick<SafetyEvent, "subject_ref">): string {
  return event.subject_ref ?? "未綁定對象";
}
export function floorZoneText(event: Pick<SafetyEvent, "floor_id" | "zone_id">): string {
  if (!event.floor_id && !event.zone_id) return "未指定樓層／區域";
  return `${event.floor_id ? `樓層 ${event.floor_id}` : "樓層未提供"}・${event.zone_id ? `區域 ${event.zone_id}` : "區域未提供"}`;
}

const transitionActionLabels: Record<string, string> = {
  acknowledge: "真人確認收到", start_response: "開始處理", confirm: "確認真偽", resolve: "結案", cancel: "取消",
};
// 已知動作給白話標籤，未知代號誠實顯示原碼，不臆造語意。
export function transitionActionLabel(code: string | null): string {
  if (!code) return "狀態更新";
  return transitionActionLabels[code] ?? code;
}

// 蒐集目前已載入事件中出現過的區域代號，供前端區域檢視篩選（伺服器端未提供 zone 查詢參數）。
export function collectZones(events: Pick<SafetyEvent, "zone_id">[]): string[] {
  return [...new Set(events.map((event) => event.zone_id).filter((zone): zone is string => !!zone))].sort();
}

export function buildSafetyQuery(filters: SafetyFilters): string {
  const query = new URLSearchParams();
  if (filters.siteId) query.set("site_id", filters.siteId);
  if (filters.eventType) query.set("event_type", filters.eventType);
  if (filters.status) query.set("status", filters.status);
  if (filters.cursor) query.set("cursor", filters.cursor);
  const encoded = query.toString();
  return encoded ? `?${encoded}` : "";
}
