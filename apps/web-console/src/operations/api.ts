export type OperationApiOptions = { token: string; siteId: string };
async function request<T>(path: string, options: OperationApiOptions, init?: RequestInit): Promise<T> {
  const response = await fetch(`${path}${path.includes("?") ? "&" : "?"}site_id=${encodeURIComponent(options.siteId)}`, {
    ...init, headers: { Authorization: `Bearer ${options.token}`, "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!response.ok) throw new Error(`操作請求失敗（HTTP ${response.status}）`);
  return await response.json() as T;
}
export function getInventorySession(id: string, options: OperationApiOptions) { return request<Record<string, unknown>>(`/v1/inventory/sessions/${encodeURIComponent(id)}`, options); }
export function getHandover(id: string, options: OperationApiOptions) { return request<Record<string, unknown>>(`/v1/handovers/${encodeURIComponent(id)}`, options); }
export function listAssets(options: OperationApiOptions, query = "") { return request<{ items: Array<Record<string, unknown>> }>(`/v1/assets${query ? `?q=${encodeURIComponent(query)}` : ""}`, options); }
export async function listPeople(options: OperationApiOptions, query = "") {
  const suffix = query ? `&q=${encodeURIComponent(query)}` : "";
  return request<{ items: Array<Record<string, unknown>> }>(`/v1/assets?asset_type=person${suffix}`, options);
}
export function createInventorySession(body: Record<string, unknown>, options: OperationApiOptions) { return request<Record<string, unknown>>("/v1/inventory/sessions", options, { method: "POST", body: JSON.stringify(body) }); }
export function createHandover(body: Record<string, unknown>, options: OperationApiOptions) { return request<Record<string, unknown>>("/v1/handovers", options, { method: "POST", body: JSON.stringify(body) }); }
function mutate(path: string, version: number, options: OperationApiOptions, body: Record<string, unknown> = {}) {
  return request<Record<string, unknown>>(path, options, { method: "POST", headers: { "If-Match": String(version) }, body: JSON.stringify(body) });
}
export const startInventory = (id: string, version: number, options: OperationApiOptions) => mutate(`/v1/inventory/sessions/${encodeURIComponent(id)}/start`, version, options, { at: new Date().toISOString() });
export const reviewInventory = (id: string, version: number, options: OperationApiOptions) => mutate(`/v1/inventory/sessions/${encodeURIComponent(id)}/review`, version, options);
export const completeInventory = (id: string, version: number, options: OperationApiOptions) => mutate(`/v1/inventory/sessions/${encodeURIComponent(id)}/complete`, version, options, { at: new Date().toISOString() });
export const cancelInventory = (id: string, version: number, options: OperationApiOptions) => mutate(`/v1/inventory/sessions/${encodeURIComponent(id)}/cancel`, version, options);
export const submitHandover = (id: string, version: number, options: OperationApiOptions, items: Array<Record<string, unknown>> = []) => mutate(`/v1/handovers/${encodeURIComponent(id)}/submit`, version, options, { items, submitted_at: new Date().toISOString(), expected_version: version });
export const acceptHandover = (id: string, version: number, options: OperationApiOptions) => mutate(`/v1/handovers/${encodeURIComponent(id)}/accept`, version, options, { receipts: {}, recompute_inputs: {}, accepted_at: new Date().toISOString(), expected_version: version });
export const rejectHandover = (id: string, version: number, options: OperationApiOptions) => mutate(`/v1/handovers/${encodeURIComponent(id)}/reject`, version, options, { reason: "現場覆核後拒絕", rejected_at: new Date().toISOString(), expected_version: version });
export const cancelHandover = (id: string, version: number, options: OperationApiOptions) => mutate(`/v1/handovers/${encodeURIComponent(id)}/cancel`, version, options);
