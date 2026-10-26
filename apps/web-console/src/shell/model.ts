export type CurrentUser = {
  id: string;
  tenant_id: string;
  display_name: string;
  roles: string[];
  site_ids: string[];
};

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function isStringArray(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === "string");
}

export function normalizeCurrentUser(value: unknown): CurrentUser {
  if (!value || typeof value !== "object") throw new Error("CURRENT_USER_CONTRACT_INVALID");
  const record = value as Record<string, unknown>;
  if (
    typeof record.id !== "string" || !UUID.test(record.id)
    || typeof record.tenant_id !== "string" || !UUID.test(record.tenant_id)
    || typeof record.display_name !== "string" || !record.display_name.trim()
    || !isStringArray(record.roles)
    || !isStringArray(record.site_ids) || !record.site_ids.every((id) => UUID.test(id))
  ) throw new Error("CURRENT_USER_CONTRACT_INVALID");
  return {
    id: record.id,
    tenant_id: record.tenant_id,
    display_name: record.display_name.trim(),
    roles: [...new Set(record.roles)],
    site_ids: [...new Set(record.site_ids)],
  };
}

export function scopeSummary(user: Pick<CurrentUser, "site_ids">): string {
  return user.site_ids.length === 0 ? "整個客戶範圍" : `${user.site_ids.length} 個站點`;
}
