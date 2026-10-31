export type ScopeType = "tenant" | "site";

export type RoleTemplate = {
  code: string;
  version: number;
  name: string;
  plain_description: string;
  capabilities: string[];
  limitations: string[];
};

export type DraftInput = {
  tenantId: string;
  roleCode: string;
  reason: string;
  scopeType: ScopeType;
  siteId: string;
  capabilities: string[];
};

export type DraftRequest = {
  tenant_id: string;
  role_code: string;
  template_code: string;
  reason: string;
  capabilities: string[];
  scope: { type: ScopeType; id?: string };
};

export type RoleRevision = {
  id: string;
  role_code: string;
  status: string;
  content_hash: string;
  row_version: number;
};

export type RoleImpact = RoleRevision & {
  added_capabilities: string[];
  removed_capabilities: string[];
  affected_users: number;
  conflicts: string[];
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const ROLE_CODE = /^[a-z][a-z0-9_]{2,63}$/;

const moduleLabels: Record<string, string> = {
  authorization: "角色與權限",
  facilities: "場域",
  assets: "資產",
  safety: "安全事件",
  inventory: "清點",
  handover: "交接",
  configuration: "設定",
  audit: "稽核",
  quota: "方案額度",
};

const capabilityLabels: Record<string, string> = {
  "authorization.role.read": "查看角色設定",
  "authorization.role.manage": "建立與調整角色",
  "authorization.role.approve": "核准升權",
  "authorization.role.activate": "啟用角色版本",
  "authorization.role.assign": "指派或撤銷角色",
  "facilities.building.read": "查看大樓",
  "facilities.building.manage": "管理大樓",
  "assets.asset.read": "查看資產",
  "assets.asset.manage": "管理資產",
  "safety.event.read": "查看安全事件",
  "safety.event.acknowledge": "確認收到安全事件",
  "safety.event.start_response": "開始處理安全事件",
  "safety.event.resolve": "結束安全事件",
  "inventory.session.manage": "管理清點工作",
  "inventory.session.execute": "執行清點工作",
  "inventory.discrepancy.review": "覆核清點差異",
  "handover.record.manage": "管理交接",
  "handover.record.execute": "執行交接",
  "configuration.setting.read": "查看設定",
  "configuration.setting.propose": "提出設定變更",
  "audit.event.read": "查看稽核紀錄",
  "quota.usage.read": "查看使用量與額度",
};

export function capabilityLabel(code: string): string {
  return capabilityLabels[code] ?? code;
}

export function groupCapabilities(capabilities: string[]) {
  const groups = new Map<string, string[]>();
  for (const capability of [...new Set(capabilities)].sort()) {
    const module = capability.split(".")[0] ?? "other";
    groups.set(module, [...(groups.get(module) ?? []), capability]);
  }
  return [...groups.entries()].map(([module, items]) => ({
    module,
    label: moduleLabels[module] ?? module,
    items: items.map((code) => ({ code, label: capabilityLabel(code) })),
  }));
}

export function validateDraft(input: DraftInput): Record<string, string> {
  const errors: Record<string, string> = {};
  if (!UUID.test(input.tenantId.trim())) errors.tenantId = "請輸入正確的客戶 UUID。";
  if (!ROLE_CODE.test(input.roleCode.trim())) errors.roleCode = "請用 3–64 個小寫英文、數字或底線，第一個字必須是英文。";
  if (input.reason.trim().length < 8) errors.reason = "請用至少 8 個字說明為什麼要建立這個角色。";
  if (input.scopeType === "site" && !UUID.test(input.siteId.trim())) errors.siteId = "選擇站點範圍時，必須輸入正確的站點 UUID。";
  return errors;
}

export function buildDraftRequest(template: RoleTemplate, input: DraftInput): DraftRequest {
  const errors = validateDraft(input);
  if (Object.keys(errors).length) throw new Error(Object.values(errors)[0]);
  return {
    tenant_id: input.tenantId.trim(),
    role_code: input.roleCode.trim(),
    template_code: template.code,
    reason: input.reason.trim(),
    capabilities: [...new Set(input.capabilities)].sort(),
    scope: input.scopeType === "site"
      ? { type: "site", id: input.siteId.trim() }
      : { type: "tenant" },
  };
}

export function summarizeImpact(impact: Pick<RoleImpact, "added_capabilities" | "removed_capabilities" | "affected_users" | "conflicts">) {
  if (impact.conflicts.length) {
    return { tone: "danger" as const, title: "目前不能送出", detail: `發現 ${impact.conflicts.length} 個規則衝突，請先修正範圍或能力。` };
  }
  if (impact.added_capabilities.length) {
    return { tone: "warning" as const, title: "需要第二人核准", detail: `新增 ${impact.added_capabilities.length} 項能力，可能影響 ${impact.affected_users} 人。` };
  }
  return { tone: "safe" as const, title: "可直接啟用", detail: `沒有新增能力；移除 ${impact.removed_capabilities.length} 項能力，可能影響 ${impact.affected_users} 人。` };
}

export function canActivate(status: string): boolean {
  return status === "APPROVED" || status === "IMPACT_PREVIEW";
}

export function makeIdempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}
